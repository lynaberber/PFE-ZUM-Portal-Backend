# ==============================================================
#  views.py — Module Télétravail (TT / Work Remotely)
# ==============================================================

# --- Imports ---
from .serializers import (
    TTSerialzer,
    CreateTTSerialzer,
    TTAdminSerialzer,
    WorkRemoteSettingsSerializer
)
from .models import (
    TT, WorkRemoteSettings, WRUserSequence, DRAFT, SUBMITTED, REJECTED, CLOSED, REOPENED, CANCELED,
    get_available_balance, count_complete_weeks, refresh_wr_balance_snapshot, WRBalanceSnapshot
)

from rest_framework.views import APIView
from rest_framework.generics import ListAPIView, RetrieveAPIView, UpdateAPIView, DestroyAPIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import ValidationError
from django.core.exceptions import FieldError

from django.db.models import Sum, Q
from django.db import transaction
from django.utils import timezone

from datetime import datetime, timedelta, time
import json
from django.conf import settings

from authentication.models import (
    User,
    ADMIN,
    TALENT_MANAGER,
    RESOURCE_MANAGER,
    PROJECT_MANAGER,
    SCRUM_MASTER
)
from attendance.models import Attendance
from project.models import Project


# ==============================================================
# PARTIE A — FONCTIONS DE CALCUL
# ==============================================================

def get_next_sequence_number(user):
    """
    Génère le prochain numéro de séquence par utilisateur pour l'année en cours.

    - Clé : l'année de CRÉATION réelle (timezone.now().year), pas l'année du
      start_date, pour éviter les décalages en début/fin d'année.
    - Atomicité : select_for_update() dans transaction.atomic() pour empêcher
      deux requêtes concurrentes d'obtenir le même numéro.
    """
    year = timezone.now().year
    with transaction.atomic():
        seq, _ = WRUserSequence.objects.select_for_update().get_or_create(
            user=user, year=year, defaults={"last_number": 0}
        )
        seq.last_number = int(seq.last_number or 0) + 1
        seq.save(update_fields=["last_number", "updated_at"])
        return seq.last_number


def ensure_missing_sequence_numbers():
    """
    Backfill missing WR sequence numbers by creation year.
    Keeps numbering global per year and deterministic.
    """
    years = TT.objects.dates('created_at', 'year')
    for year_date in years:
        year = year_date.year
        user_ids = (
            TT.objects.filter(created_at__year=year)
            .values_list("user_id", flat=True)
            .distinct()
        )
        for user_id in user_ids:
            with transaction.atomic():
                all_plans = (
                    TT.objects.select_for_update()
                    .filter(created_at__year=year, user_id=user_id)
                    .order_by("created_at", "id")
                )

                # Cleanup: ensure per-user sequence is continuous and ordered
                seq_num = 1
                for plan in all_plans:
                    if plan.sequence_number != seq_num:
                        plan.sequence_number = seq_num
                        plan.save(update_fields=["sequence_number"])
                    seq_num += 1

                last_number = max(0, seq_num - 1)
                WRUserSequence.objects.select_for_update().update_or_create(
                    user_id=user_id, year=year, defaults={"last_number": last_number}
                )


def calculate_working_days(start_date, end_date, day_type='Full Day', dates_details=None):
    """
    Compte les jours ouvrables entre deux dates.
    Si dates_details est fourni, on utilise les détails précis.
    """
    if dates_details:
        try:
            dates = json.loads(dates_details)
            count = 0
            for d in dates:
                if d.get('day_type') in ['Morning', 'Evening']:
                    count += 0.5
                else:
                    count += 1
            return count
        except:
            pass

    count = 0
    current = start_date
    while current <= end_date:
        if current.weekday() < 5:
            count += 1
        current += timedelta(days=1)

    if day_type in ['Morning', 'Evening']:
        return count * 0.5

    return count


def get_week_of_month(today):
    """
    Retourne le numéro de semaine dans le mois courant.
    Commence à 1 pour assurer que la première semaine (même partielle) compte.
    """
    first_day_of_month = today.replace(day=1)
    mondays_count = 1
    current = first_day_of_month
    while current <= today:
        if current.weekday() == 0 and current.day > 1:
            mondays_count += 1
        current += timedelta(days=1)
    return mondays_count


def count_mondays_in_month(year, month):
    """
    Compte le nombre de lundis dans un mois donné.
    """
    first_day = datetime(year, month, 1).date()
    if month == 12:
        last_day = datetime(year + 1, 1, 1).date() - timedelta(days=1)
    else:
        last_day = datetime(year, month + 1, 1).date() - timedelta(days=1)

    mondays = 0
    curr = first_day
    while curr <= last_day:
        if curr.weekday() == 0:
            mondays += 1
        curr += timedelta(days=1)
    return mondays



def count_complete_weeks(start_date, today):
    """
    Compte le nombre de semaines complètes (lun.→dim.) écoulées
    depuis start_date jusqu'à today (inclus).
    """
    # Aligner les deux dates sur le lundi de leur semaine respective
    start_monday = start_date - timedelta(days=start_date.weekday())
    today_monday = today   - timedelta(days=today.weekday())
    delta = today_monday - start_monday
    return max(0, delta.days // 7)


def get_available_balance(user, target_date=None):
    """
    Calcule le solde WR accumulé (déplacé dans models.py).
    """
    from .models import get_available_balance as calc_balance
    return calc_balance(user, target_date)


def update_expired_plans(queryset):
    """
    Met à jour automatiquement les plans expirés (tt_end < today) en statut 'Closed'.
    Fait en base de données pour plus de cohérence.
    """
    today = timezone.now().date()
    expired_plans = queryset.filter(
        status__in=[SUBMITTED, REOPENED],
        tt_end__lt=today
    )
    if expired_plans.exists():
        expired_plans.update(status=CLOSED, closed_at=timezone.now())


# ==============================================================
# PARTIE B — FONCTIONS DE CONTRÔLE
# ==============================================================

def has_tt_overlap(user, start_date, end_date, dates_details=None, exclude_id=None):
    """
    Vérifie si une demande WR chevauche une demande existante.
    Retourne la première date en conflit (YYYY-MM-DD) ou None.
    """
    existing_qs = TT.objects.filter(
        user=user,
        status__in=[SUBMITTED, CLOSED, REOPENED],
        tt_start__lte=end_date,
        tt_end__gte=start_date
    )

    if exclude_id:
        existing_qs = existing_qs.exclude(id=exclude_id)

    if not existing_qs.exists():
        return None

    requested_dates = set()
    if dates_details:
        # Rule: Selection Period
        # New requests: Up to 2 calendar weeks. Edits: Single week only.
        week_refs = set()
        try:
            dates = json.loads(dates_details)
        except Exception:
            dates = []

        for d in dates:
            date_str = d.get('date')
            if not date_str:
                continue
            requested_dates.add(date_str)
            dt = datetime.strptime(date_str, '%Y-%m-%d').date()
            mon = dt - timedelta(days=dt.weekday())
            week_refs.add(mon)

        max_weeks = 2 if exclude_id is None else 1
        if len(week_refs) > max_weeks:
            msg = f"Selection must be within a single calendar week for edits." if max_weeks == 1 else "Selection cannot span more than 2 calendar weeks."
            # Do not raise here (would become a 500 in some call paths).
            # Return a special marker string and let the caller map to a proper 400.
            return f"__SELECTION_PERIOD__:{msg}"
    
    if not requested_dates:
        curr = start_date
        while curr <= end_date:
            if curr.weekday() < 5:
                requested_dates.add(curr.strftime('%Y-%m-%d'))
            curr += timedelta(days=1)

    for existing in existing_qs:
        if existing.dates_details:
            try:
                exist_dates = json.loads(existing.dates_details)
                for ed in exist_dates:
                    if ed['date'] in requested_dates:
                        return ed['date']
            except:
                pass
        else:
            curr = max(start_date, existing.tt_start)
            end = min(end_date, existing.tt_end)
            while curr <= end:
                if curr.weekday() < 5 and curr.strftime('%Y-%m-%d') in requested_dates:
                    return curr.strftime('%Y-%m-%d')
                curr += timedelta(days=1)

    return None


def has_leave_overlap(user, start_date, end_date):
    """
    Vérifie si l'utilisateur a un congé APPROUVÉ sur ces dates.

    Important:
    - On s'appuie sur le module `leave` (source de vérité des statuts),
      pas sur `Attendance` qui peut contenir des lignes historiques/non nettoyées.
    - Les congés `Cancelled/Declined/Draft/Pending/Reopened` ne doivent pas bloquer un WR.

    Retourne la date YYYY-MM-DD du premier conflit trouvé, ou None.
    """
    try:
        from leave.models import Leave
    except Exception:
        # If leave app is not available for any reason, fail open (do not block WR).
        return None

    qs = Leave.objects.filter(
        user=user,
        status="Approved",
        leave_start__lte=end_date,
        leave_end__gte=start_date,
    ).order_by("leave_start")

    first = qs.first()
    if not first:
        return None

    conflict_date = max(start_date, first.leave_start)
    if conflict_date > end_date:
        return None
    return conflict_date.strftime("%Y-%m-%d")


def has_active_project_allocation(user):
    """
    Checks whether the user is allocated to at least one active project.
    """
    try:
        return Project.objects.filter(status='Active', users=user).exists()
    except FieldError:
        return User.objects.filter(id=user.id, users__status='Active').exists()


def deadline_not_passed(target_date):
    """
    Vérifie si la deadline de soumission est encore valide.
    Règle : avant Jeudi 23:59 de la semaine précédente.
    """
    wr_settings = WorkRemoteSettings.objects.first()
    if wr_settings is None:
        wr_settings = WorkRemoteSettings.objects.create()

    now = timezone.now()
    today = timezone.localdate()

    # ✅ Nouvelle règle (alignée UI): la semaine actuelle ne doit pas être bloquée par
    # la deadline de soumission (qui vise principalement les semaines futures).
    # On autorise donc la soumission Regular pour les dates de la semaine courante
    # (les validations "past date" restent gérées ailleurs).
    monday_current_week = today - timedelta(days=today.weekday())
    monday_target_week = target_date - timedelta(days=target_date.weekday())
    if monday_target_week == monday_current_week:
        return True

    monday_of_target_week = target_date - timedelta(days=target_date.weekday())
    deadline_date = monday_of_target_week - timedelta(days=4)
    deadline_dt = timezone.make_aware(datetime.combine(deadline_date, wr_settings.submission_deadline_time))
    return now <= deadline_dt


def validate_tt_request(user, start_date, end_date, day_type, tt_id=None,
                        remote_type='Regular', dates_details=None, skip_deadline_check=False):
    """
    Valide une demande WR avant création ou soumission.
    Retourne un message d'erreur ou None si tout est OK.
    """
    wr_settings = WorkRemoteSettings.objects.first()
    if wr_settings is None:
        wr_settings = WorkRemoteSettings.objects.create()

    now = timezone.now()

    # FDD: If user has no active project allocation, the WR should still be submittable
    # (it will be visible to TM/Admin globally, and scoped to RM via queryset rules).

    # RÈGLE 1 : Vérifier la deadline
    if not skip_deadline_check:
        if remote_type == 'Emergency':
            if now.date() > start_date:
                return "Unable to Submit\nEmergency requests cannot be submitted for past dates."
            if now.date() == start_date and now.time() > wr_settings.emergency_wr_deadline:
                return (
                    "Unable to Submit\nEmergency deadline exceeded for today. "
                    f"Cutoff time is {wr_settings.emergency_wr_deadline.strftime('%H:%M')}."
                )
        else:
            if not deadline_not_passed(start_date):
                # Deadline is calculated as (monday_of_target_week - 4 days) at submission_deadline_time.
                monday = start_date - timedelta(days=start_date.weekday())
                deadline_date = monday - timedelta(days=4)
                deadline_dt = datetime.combine(deadline_date, wr_settings.submission_deadline_time)
                return (
                    "Unable to Submit\nRegular deadline exceeded. "
                    f"Deadline was {deadline_dt.strftime('%Y-%m-%d %H:%M')}."
                )

    # RÈGLE 2 : Pas de chevauchement avec d'autres WR
    overlap = has_tt_overlap(user, start_date, end_date, dates_details=dates_details, exclude_id=tt_id)
    if isinstance(overlap, str) and overlap.startswith("__SELECTION_PERIOD__:"):
        return f"Unable to Submit\n{overlap.split(':', 1)[1]}"
    if overlap:
        return f"Unable to Submit\nDate {overlap} overlaps with another Working Remotely request."

    # RÈGLE 3 : Pas de chevauchement avec des congés APPROUVÉS
    leave_overlap_date = has_leave_overlap(user, start_date, end_date)
    if leave_overlap_date:
        return f"Unable to Submit\nOverlaps with an approved leave on {leave_overlap_date}."

    # RÈGLE 4 : Vérification du solde accumulé (système bancaire)
    balance = get_available_balance(user, target_date=start_date)
    days_needed = calculate_working_days(start_date, end_date, day_type, dates_details=dates_details)
    if days_needed > balance:
        return (
            f"Unable to Submit\u005cnYou no longer have the required balance. "
            f"Requesting {days_needed:.1f} day(s) but your current WR balance is {balance:.1f} day(s)."
        )

    # RÈGLE 6 : Vérifier max jours consécutifs
    lookback = start_date - timedelta(days=7)
    lookforward = end_date + timedelta(days=7)

    existing_dates_set = set()
    other_requests = TT.objects.filter(
        user=user,
        status__in=[SUBMITTED, CLOSED, REOPENED],
        tt_start__lte=lookforward,
        tt_end__gte=lookback
    )
    if tt_id:
        other_requests = other_requests.exclude(id=tt_id)

    for r in other_requests:
        if r.dates_details:
            try:
                dt_list = json.loads(r.dates_details)
                for d in dt_list:
                    existing_dates_set.add(d['date'])
            except:
                pass

    if dates_details:
        try:
            new_dt_list = json.loads(dates_details)
            for d in new_dt_list:
                existing_dates_set.add(d['date'])
        except:
            pass
    else:
        curr = start_date
        while curr <= end_date:
            if curr.weekday() < 5:
                existing_dates_set.add(curr.strftime('%Y-%m-%d'))
            curr += timedelta(days=1)

    all_dates_sorted = sorted(list(existing_dates_set))
    max_streak = 0
    current_streak = 0
    last_working_day = None

    for date_str in all_dates_sorted:
        d_obj = timezone.datetime.strptime(date_str, '%Y-%m-%d').date()
        if last_working_day:
            expected = last_working_day + timedelta(days=1)
            if d_obj.weekday() == 0 and last_working_day.weekday() == 4:
                expected = last_working_day + timedelta(days=3)
            if d_obj == expected:
                current_streak += 1
            else:
                current_streak = 1
        else:
            current_streak = 1

        max_streak = max(max_streak, current_streak)
        last_working_day = d_obj

    if max_streak > wr_settings.max_consecutive_days:
        return (
            "Unable to Submit\nMax consecutive remote working days exceeded "
            f"(limit={wr_settings.max_consecutive_days})."
        )

    return None


def get_filtered_queryset(user):
    """
    Filtre les demandes selon le rôle de l'utilisateur.

    Scope matrix (FDD/TM):
    - Admin / Talent Manager : all employees
    - Resource Manager       : employees allocated to any active project (Project.assigned_to)
    - Project Manager        : employees of his active projects
    - Scrum Master           : employees of his active sprint/team
    - Simple User            : own plans only

    NOTE: Only Active projects are considered for PM/SM/RM scoping
    to avoid showing plans from completed/suspended project members.
    """
    role = user.role.name
    all_requests = TT.objects.exclude(status=DRAFT).exclude(hidden_by_manager=True)

    if role == SCRUM_MASTER:
        his_projects = Project.objects.filter(scrum_master=user.id, status='Active')
        his_team = User.objects.filter(users__in=his_projects).distinct()
        return all_requests.filter(Q(user__in=his_team) | Q(user=user))

    if role == PROJECT_MANAGER:
        his_projects = Project.objects.filter(project_manager=user.id, status='Active')
        his_team = User.objects.filter(users__in=his_projects).distinct()
        return all_requests.filter(Q(user__in=his_team) | Q(user=user))

    # RM : employees allocated to any active project (resources allocation against projects)
    if role == RESOURCE_MANAGER:
        active_projects = Project.objects.filter(status='Active')
        allocated_users = User.objects.filter(users__in=active_projects).distinct()
        # FDD: In case an employee has no allocation, WR plan goes to TM and RM.
        # TM already sees all requests; RM must also see "unallocated" employees.
        unallocated_users = User.objects.exclude(users__status='Active').distinct()
        return all_requests.filter(Q(user__in=allocated_users) | Q(user__in=unallocated_users) | Q(user=user))

    if role in [ADMIN, TALENT_MANAGER]:
        return all_requests

    return all_requests.filter(user=user)


# ==============================================================
# PARTIE C — VUES API
# ==============================================================

class TTRequestView(APIView):
    """
    Vue 1 : Créer une nouvelle demande WR
    URL : POST /tt/create/
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        import traceback
        try:
            update_expired_plans(TT.objects.all())
            serializer = CreateTTSerialzer(data=request.data)
            serializer.is_valid(raise_exception=True)

            user = serializer.validated_data['user']
            start_date = serializer.validated_data['tt_start']
            end_date = serializer.validated_data['tt_end']
            day_type = serializer.validated_data.get('day_type', 'Full Day')
            dates_details = request.data.get('dates_details')
            new_status = request.data.get('status', DRAFT)
            remote_type = serializer.validated_data.get('remote_type', 'Regular')

            # Restriction : Admin et Resource Manager ne peuvent pas créer pour eux-mêmes
            role_name = request.user.role.name if (request.user.role and hasattr(request.user.role, 'name')) else None
            if role_name in [ADMIN, RESOURCE_MANAGER] and request.user == user:
                return Response(
                    {'error': 'Admin and Resource Managers are not allowed to create WR plans for themselves.'},
                    status=status.HTTP_403_FORBIDDEN
                )

            # Numéro de séquence par utilisateur et par année (atomique, sans doublon)
            # Generated on creation so Draft also has an ID.
            next_sequence = get_next_sequence_number(user)

            # Validation métier (seulement si soumission directe)
            if new_status == SUBMITTED:
                error_message = validate_tt_request(
                    user, start_date, end_date, day_type,
                    remote_type=remote_type, dates_details=dates_details
                )
                if error_message:
                    return Response({'error': error_message}, status=status.HTTP_400_BAD_REQUEST)

                # Rule: Regular plans must never store a reason
                reason_to_save = request.data.get('reason', '') if remote_type == 'Emergency' else None
                instance = serializer.save(
                    status=SUBMITTED,
                    sequence_number=next_sequence,
                    dates_details=dates_details,
                    number_of_days=calculate_working_days(start_date, end_date, day_type, dates_details=dates_details),
                    submitted_at=timezone.now(),
                    reason=reason_to_save
                )
                refresh_wr_balance_snapshot(user)
            else:
                # Draft : pas de validation métier, on sauvegarde directement
                # Rule: Regular plans must never store a reason
                reason_to_save = request.data.get('reason', '') if remote_type == 'Emergency' else None
                serializer.save(
                    status=DRAFT,
                    sequence_number=next_sequence,
                    dates_details=dates_details,
                    number_of_days=calculate_working_days(start_date, end_date, day_type, dates_details=dates_details),
                    reason=reason_to_save
                )
                refresh_wr_balance_snapshot(user)

            return Response(serializer.data, status=201)

        except Exception as e:
            return Response(
                {'error': str(e), 'traceback': traceback.format_exc()},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class TTUpdateView(UpdateAPIView):
    """
    Vue 2 : Modifier ou changer le statut d'une demande existante
    URL : PUT /tt/edit/<id>
    """
    permission_classes = [IsAuthenticated]
    queryset = TT.objects.all()
    serializer_class = CreateTTSerialzer
    lookup_field = 'id'

    def post(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        import traceback
        try:
            instance = self.get_object()
            update_expired_plans(TT.objects.filter(user=instance.user))
            new_status = request.data.get('status')

            serializer = self.get_serializer(instance, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)

            start_date = serializer.validated_data.get('tt_start', instance.tt_start)
            end_date = serializer.validated_data.get('tt_end', instance.tt_end)
            day_type = serializer.validated_data.get('day_type', instance.day_type)
            remote_type = serializer.validated_data.get('remote_type', instance.remote_type)

            # --- CAS 1 : Soumission ---
            if new_status == SUBMITTED:
                role_name = request.user.role.name if (request.user.role and hasattr(request.user.role, 'name')) else None
                # Resource Manager cannot submit for themselves; Admin is allowed (full access like TM).
                if role_name in [RESOURCE_MANAGER] and request.user == instance.user:
                    return Response(
                        {'error': 'Admin and Resource Managers are not allowed to submit WR plans for themselves.'},
                        status=status.HTTP_403_FORBIDDEN
                    )

                is_reopened_plan = instance.status == REOPENED

                error_message = validate_tt_request(
                    instance.user, start_date, end_date, day_type,
                    tt_id=instance.id, remote_type=remote_type,
                    dates_details=request.data.get('dates_details', instance.dates_details),
                    skip_deadline_check=is_reopened_plan
                )
                if error_message:
                    return Response({'error': error_message}, status=status.HTTP_400_BAD_REQUEST)

                # Assigner un numéro de séquence si absent (atomique, sans doublon)
                if not instance.sequence_number:
                    instance.sequence_number = get_next_sequence_number(instance.user)

                new_dates_details = request.data.get('dates_details', instance.dates_details)
                instance.status = SUBMITTED
                instance.submitted_at = timezone.now()
                instance.tt_start = start_date
                instance.tt_end = end_date
                instance.day_type = day_type
                instance.remote_type = remote_type
                if 'dates_details' in request.data:
                    instance.dates_details = request.data['dates_details']
                # Rule: Regular plans must never store a reason
                if remote_type == 'Regular':
                    instance.reason = None
                elif 'reason' in request.data:
                    instance.reason = request.data['reason']
                if 'notes' in request.data:
                    instance.notes = request.data['notes']
                instance.number_of_days = calculate_working_days(start_date, end_date, day_type, dates_details=new_dates_details)
                instance.save()
                refresh_wr_balance_snapshot(instance.user)
                return Response({'message': 'Request submitted successfully.'})

            # --- CAS 2 : Actions manager (Reject, Reopen) ---
            # NOTE: If an employee is just 'saving' modifications to an already REOPENED plan, we skip this block 
            # to avoid the manager role check.
            if new_status in [REJECTED, REOPENED] and not (new_status == REOPENED and instance.status == REOPENED and instance.user == request.user):
                action_map = {REJECTED: 'reject', REOPENED: 'reopen'}
                action_verb = action_map.get(new_status, new_status.lower())

                role_name = request.user.role.name if (request.user.role and hasattr(request.user.role, 'name')) else None
                if role_name not in [ADMIN, TALENT_MANAGER, RESOURCE_MANAGER, PROJECT_MANAGER, SCRUM_MASTER]:
                    return Response(
                        {'error': f'Only Managers can {action_verb} requests.'},
                        status=status.HTTP_403_FORBIDDEN
                    )

                if new_status in [REJECTED, REOPENED]:
                    if 'manager_comment' not in request.data or not request.data['manager_comment'].strip():
                        return Response(
                            {'error': f'A reason is required to {action_verb} the request.'},
                            status=status.HTTP_400_BAD_REQUEST
                        )

                instance.status = new_status
                if 'manager_comment' in request.data:
                    instance.manager_comment = request.data['manager_comment']

                if new_status == REJECTED:
                    instance.rejected_at = timezone.now()
                elif new_status == REOPENED:
                    instance.reopened_at = timezone.now()
                instance.save()
                refresh_wr_balance_snapshot(instance.user)
                return Response({'message': f'Request {new_status.lower()} successfully.'})

            # --- CAS 3 : Annulation ---
            if new_status == CANCELED:
                role_name = request.user.role.name if (request.user.role and hasattr(request.user.role, 'name')) else None
                if request.user != instance.user and role_name not in [ADMIN, TALENT_MANAGER]:
                    return Response(
                        {'error': 'You do not have permission to cancel this plan.'},
                        status=status.HTTP_403_FORBIDDEN
                    )
                now = timezone.now()
                limit_time = time(8, 30)
                if now.date() < instance.tt_start or (now.date() == instance.tt_start and now.time() < limit_time):
                    instance.status = CANCELED
                    instance.canceled_at = timezone.now()
                    instance.save()
                    refresh_wr_balance_snapshot(instance.user)
                    return Response({'message': 'Request canceled successfully.'})
                else:
                    return Response(
                        {'error': 'Cancellation only allowed before 8:30 AM on the start date.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # --- CAS 4 : Sauvegarde Modifications (DRAFT ou REOPENED par l'owner) ---
            if new_status == DRAFT or (new_status == REOPENED and instance.status == REOPENED and instance.user == request.user):
                role_name = request.user.role.name if (request.user.role and hasattr(request.user.role, 'name')) else None
                if new_status == DRAFT and request.user != instance.user and role_name not in [ADMIN, TALENT_MANAGER]:
                    return Response(
                        {'error': 'You do not have permission to edit this plan.'},
                        status=status.HTTP_403_FORBIDDEN
                    )
                dates_details = request.data.get('dates_details', instance.dates_details)
                instance.tt_start = start_date
                instance.tt_end = end_date
                instance.day_type = day_type
                instance.remote_type = remote_type
                if 'dates_details' in request.data:
                    instance.dates_details = request.data['dates_details']
                # Rule: Regular plans must never store a reason
                if remote_type == 'Regular':
                    instance.reason = None
                elif 'reason' in request.data:
                    instance.reason = request.data['reason']
                if 'notes' in request.data:
                    instance.notes = request.data['notes']
                instance.number_of_days = calculate_working_days(start_date, end_date, day_type, dates_details=dates_details)
                instance.status = new_status
                instance.save()
                refresh_wr_balance_snapshot(instance.user)
                msg = 'Draft saved successfully.' if new_status == DRAFT else 'Changes saved successfully.'
                return Response({'message': msg})

            return Response({'error': f'Unsupported status: {new_status}'}, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return Response(
                {'error': str(e), 'traceback': traceback.format_exc()},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class TTDeleteView(DestroyAPIView):
    """
    Vue 3 : Supprimer une demande
    URL : DELETE /tt/delete/<id>
    """
    permission_classes = [IsAuthenticated]
    queryset = TT.objects.all()
    serializer_class = CreateTTSerialzer
    lookup_field = 'id'

    def perform_destroy(self, instance):
        year = instance.created_at.year
        snapshot_user = instance.user
        super().perform_destroy(instance)
        
        # Réorganiser la séquence pour l'année sans laisser de trou
        with transaction.atomic():
            tts = TT.objects.select_for_update().filter(
                created_at__year=year
            ).exclude(sequence_number__isnull=True).order_by('created_at', 'id')
            
            for index, tt in enumerate(tts, start=1):
                if tt.sequence_number != index:
                    tt.sequence_number = index
                    tt.save(update_fields=['sequence_number'])
        refresh_wr_balance_snapshot(snapshot_user)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        user = request.user
        role = user.role.name if (user.role and hasattr(user.role, 'name')) else None
        manager_roles = [ADMIN, TALENT_MANAGER, RESOURCE_MANAGER, PROJECT_MANAGER, SCRUM_MASTER]

        # Seul Admin peut supprimer un plan Submitted
        if instance.status == SUBMITTED:
            if role != ADMIN:
                return Response(
                    {'error': 'Only Admin can delete a Submitted Working Remotely plan.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        # Managers : soft-delete pour Closed (l'ID reste en base)
        if role in manager_roles:
            if instance.status not in [DRAFT, CANCELED, CLOSED, SUBMITTED, REJECTED]:
                return Response(
                    {'error': f'Cannot delete a plan with status: {instance.status}.'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            if instance.status == CLOSED:
                # Soft delete : masquer sans supprimer (l'ID WR est conservé)
                instance.hidden_by_manager = True
                instance.save()
            else:
                self.perform_destroy(instance)
            return Response({'message': 'Plan deleted successfully from team view.'}, status=status.HTTP_200_OK)

        # Propriétaire : peut supprimer ses propres Draft ou Canceled
        if instance.user == user and instance.status in [DRAFT, CANCELED]:
            self.perform_destroy(instance)
            return Response({'message': 'Plan deleted successfully.'}, status=status.HTTP_200_OK)

        return Response(
            {'error': 'You do not have permission to delete this plan.'},
            status=status.HTTP_403_FORBIDDEN
        )


class TTListByUserView(ListAPIView):
    """
    Vue 4 : Voir toutes les demandes d'un employé précis
    URL : GET /tt/<user_id>
    """
    permission_classes = [IsAuthenticated]
    serializer_class = TTSerialzer

    def get_queryset(self):
        user_id = self.kwargs['user_id']
        ensure_missing_sequence_numbers()
        qs = TT.objects.filter(user_id=user_id).order_by('-tt_start')
        update_expired_plans(qs)
        return qs


class TTList(ListAPIView):
    """
    Vue 5 : Voir la liste filtrée selon le rôle
    URL : GET /tt/
    """
    permission_classes = [IsAuthenticated]
    serializer_class = TTAdminSerialzer

    def get_queryset(self):
        ensure_missing_sequence_numbers()
        qs = get_filtered_queryset(self.request.user)
        update_expired_plans(qs)
        return qs.order_by('-tt_start', '-status')


class EmployeeWRPlansView(APIView):
    """
    Vue 6 : Voir les plans WR de l'équipe (pour managers)
    URL : GET /tt/ttapprovers/<user_id>
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, user_id):
        ensure_missing_sequence_numbers()
        user = User.objects.get(id=user_id)
        team_plans = get_filtered_queryset(user).filter(
            status__in=[SUBMITTED, REOPENED]
        ).exclude(user_id=user_id)
        update_expired_plans(team_plans)
        return Response(TTAdminSerialzer(team_plans, many=True).data)


class RemainingTT(RetrieveAPIView):
    """
    Vue 7 : Voir le solde restant d'un employé
    URL : GET /tt/remain/<user_id>
    """
    permission_classes = [IsAuthenticated]

    def retrieve(self, request, *args, **kwargs):
        user_id = self.kwargs['user_id']
        user = User.objects.get(id=user_id)
        
        # Ensure expired plans are closed before calculating balance
        update_expired_plans(TT.objects.filter(user=user))

        wr_settings = WorkRemoteSettings.objects.first()
        if not wr_settings:
            wr_settings = WorkRemoteSettings.objects.create()

        snapshot = WRBalanceSnapshot.objects.filter(user=user).first()
        if snapshot:
            balance = float(snapshot.balance or 0.0)
        else:
            balance = get_available_balance(user)  # accumulated balance
            refresh_wr_balance_snapshot(user)
        tt_per_week = float(user.ttamount if user.ttamount is not None else 2.0)
        max_cap     = float(wr_settings.max_consecutive_days or 5)

        return Response({
            'remaining_TT':  balance,      # current accumulated balance
            'tt_limit':      tt_per_week,  # earning rate per week
            'max_balance':   max_cap,      # bank ceiling
        })


class WorkRemoteSettingsView(APIView):
    """
    Vue 8 : Lire ou modifier les paramètres globaux
    URL : GET/PUT /tt/settings/
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        wr_settings = WorkRemoteSettings.objects.first()
        if wr_settings is None:
            wr_settings = WorkRemoteSettings.objects.create()
        return Response(WorkRemoteSettingsSerializer(wr_settings).data)

    def put(self, request):
        wr_settings = WorkRemoteSettings.objects.first()
        if wr_settings is None:
            wr_settings = WorkRemoteSettings.objects.create()
        serializer = WorkRemoteSettingsSerializer(wr_settings, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class TTAdminHeaderView(APIView):
    """
    Vue 9 : Statistiques pour le tableau de bord admin
    URL : GET /tt/header

    Stats are scoped per role:
    - Admin / Talent Manager : global stats (all employees)
    - Project Manager        : stats for employees on his active projects
    - Scrum Master           : stats for employees on his active sprints/teams
    - Resource Manager       : stats for employees allocated to any active project
    - Simple User            : own stats only
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        today = timezone.now().date()
        user = request.user
        role = user.role.name if user.role else ''

        # Build a role-scoped base queryset
        if role in [ADMIN, TALENT_MANAGER]:
            base_qs = TT.objects.all()
        elif role == SCRUM_MASTER:
            his_projects = Project.objects.filter(scrum_master=user.id, status='Active')
            his_team = User.objects.filter(users__in=his_projects).distinct()
            base_qs = TT.objects.filter(Q(user__in=his_team) | Q(user=user))
        elif role == PROJECT_MANAGER:
            his_projects = Project.objects.filter(project_manager=user.id, status='Active')
            his_team = User.objects.filter(users__in=his_projects).distinct()
            base_qs = TT.objects.filter(Q(user__in=his_team) | Q(user=user))
        elif role == RESOURCE_MANAGER:
            active_projects = Project.objects.filter(status='Active')
            allocated_users = User.objects.filter(users__in=active_projects).distinct()
            base_qs = TT.objects.filter(Q(user__in=allocated_users) | Q(user=user))
        else:
            base_qs = TT.objects.filter(user=user)

        data = {
            "presents": base_qs.filter(
                tt_start__lte=today,
                tt_end__gte=today,
                status=SUBMITTED
            ).count(),
            "planned": base_qs.filter(
                tt_start__gt=today,
                status=SUBMITTED
            ).count(),
            "unplanned": base_qs.filter(
                remote_type='Emergency',
                status=SUBMITTED
            ).count(),
            "pending": 0
        }
        return Response(data)


class WRScopeUsersView(APIView):
    """
    Vue 10 : Retourne la liste des utilisateurs dont les plans WR sont
    visibles par l'utilisateur connecté (selon son rôle/scope).
    URL : GET /tt/scope-users/

    Utilisé pour alimenter le filtre "Employé" dans la vue admin WR.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from authentication.serializers import userSerializer as WRUserSerializer
        user = request.user
        role = user.role.name if user.role else ''

        # Admin et Talent Manager voient tous les employés
        if role in [ADMIN, TALENT_MANAGER]:
            users = User.objects.all()
        else:
            # Pour les autres rôles, extraire les utilisateurs depuis le queryset filtré
            scoped_qs = get_filtered_queryset(user)
            user_ids = scoped_qs.values_list('user_id', flat=True).distinct()
            users = User.objects.filter(id__in=user_ids)

        return Response(WRUserSerializer(users, many=True).data)