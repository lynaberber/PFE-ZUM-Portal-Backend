import json
import os
import uuid
from calendar import monthrange
from datetime import timedelta
from decimal import Decimal
from django.db.models import Q, Sum
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.authentication import JWTAuthentication
from attendance.models import Attendance
from exit.models import Exit, ExitSettings
from forecast_allocation.models import ForecastAllocation
from forecast_project.models import ForecastProject
from leave.models import Leave, LeaveType
from project.models import Project
from TT.models import TT, WorkRemoteSettings, get_available_balance
from timesheets.models import Timesheet
from .pdf_loader import retrieve_relevant_context
from .models import ChatConversation, ChatHistory, ChatMessage

try:
    from google import genai
except ImportError:
    genai = None

if genai is None:
    try:
        import google.generativeai as legacy_genai
    except ImportError:
        legacy_genai = None
else:
    legacy_genai = None


GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-1.5-flash")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

if genai and GEMINI_API_KEY:
    client = genai.Client(api_key=GEMINI_API_KEY)
    gemini_sdk = "genai"
elif legacy_genai and GEMINI_API_KEY:
    legacy_genai.configure(api_key=GEMINI_API_KEY)
    client = legacy_genai.GenerativeModel(GEMINI_MODEL.replace("models/", ""))
    gemini_sdk = "legacy_genai"
else:
    client = None
    gemini_sdk = None

SYSTEM_PROMPT = """
You are Zumi, a warm and friendly HR assistant for ZUM-IT company.
You help employees understand company rules and procedures.

Your rules:
- Always answer based ONLY on the provided official document excerpts and authenticated employee context.
- Always answer in English.
- Be warm, human, and friendly.
- Understand the user's intent even if the message is informal, short, badly written, or contains spelling mistakes.
- If the user writes in another language, understand the intent but answer in English.
- Do not copy raw document fragments. Explain the answer clearly in your own words.
- Give the direct answer first, then add useful details.
- If the document contains multiple relevant rules, organize them in short bullets.
- If the user only greets you, greet them naturally and ask how you can help with HR topics.
- For personal questions, use only the authenticated employee context. Never expose another employee's private data.
- If something is not covered in the excerpts or employee context, kindly say so and suggest contacting the relevant manager.
- Never invent information that is not in the provided context.
"""

def is_quota_error(error):
    error_text = str(error).lower()
    return (
        "429" in error_text
        or "resource_exhausted" in error_text
        or "quota exceeded" in error_text
    )


def build_gemini_error_response(error):
    if is_quota_error(error):
        return JsonResponse({
            "error": "Gemini quota is not available for this API key/project.",
            "details": (
                "Google returned a quota error. If the quota limit is 0, the issue is usually "
                "the Google Cloud project, API key, free-tier, or billing configuration."
            ),
            "source": "gemini",
            "model": GEMINI_MODEL,
        }, status=429)

    return JsonResponse({
        "error": "Gemini did not return an answer.",
        "details": str(error),
        "source": "gemini",
        "model": GEMINI_MODEL,
    }, status=502)


def generate_gemini_answer(prompt):
    if gemini_sdk == "genai":
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
        )
        return response.text

    response = client.generate_content(prompt)
    return response.text


def serialize_conversation(conversation):
    last_message = conversation.messages.order_by("-created_at").first()
    return {
        "id": str(conversation.id),
        "title": conversation.title,
        "is_pinned": conversation.is_pinned,
        "created_at": conversation.created_at.isoformat(),
        "updated_at": conversation.updated_at.isoformat(),
        "last_message": last_message.content[:160] if last_message else "",
    }


def serialize_message(message):
    return {
        "id": message.id,
        "role": message.role,
        "content": message.content,
        "source": message.source,
        "is_edited": message.is_edited,
        "created_at": message.created_at.isoformat(),
        "updated_at": message.updated_at.isoformat(),
    }


def build_conversation_title(message):
    words = " ".join(message.strip().split())
    return words[:80] if words else "New conversation"


def get_month_bounds():
    today = timezone.localdate()
    first_day = today.replace(day=1)
    last_day = today.replace(day=monthrange(today.year, today.month)[1])
    return first_day, last_day


def working_days_between(start_date, end_date):
    if not start_date or not end_date:
        return 0

    day_count = 0
    current = start_date
    while current <= end_date:
        if current.weekday() < 5:
            day_count += 1
        current += timedelta(days=1)
    return day_count


def format_date(value):
    if not value:
        return "N/A"
    if hasattr(value, "date"):
        return value.date()
    return value


def summarize_queryset(items, empty_text):
    lines = list(items)
    return "\n".join(lines) if lines else f"- {empty_text}"


def build_user_context(user):
    month_start, month_end = get_month_bounds()
    monthly_capacity = Decimal(working_days_between(month_start, month_end) * 8)

    real_projects = Project.objects.filter(
        Q(assigned_to=user) | Q(project_manager=user) | Q(scrum_master=user)
    ).distinct().select_related("customer", "project_manager", "scrum_master")

    forecast_projects = ForecastProject.objects.filter(
        Q(assigned_to=user) | Q(project_manager=user) | Q(scrum_master=user)
    ).distinct().select_related("customer", "project_manager", "scrum_master")

    timesheets = (
        Timesheet.objects
        .filter(employee=user, date__gte=month_start, date__lte=month_end)
        .values("project__id", "project__name", "project__abbreviation")
        .annotate(
            billable=Sum("billablehours"),
            not_billable=Sum("notbillablehours"),
        )
    )

    actual_allocations = {}
    for item in timesheets:
        billable = item["billable"] or Decimal("0")
        allocation_pct = (
            round((billable / monthly_capacity) * Decimal("100"), 2)
            if monthly_capacity
            else Decimal("0")
        )
        actual_allocations[item["project__id"]] = {
            "billable_hours": str(billable),
            "not_billable_hours": str(item["not_billable"] or Decimal("0")),
            "allocation_percent_this_month": str(allocation_pct),
        }

    project_lines = []
    for project in real_projects[:12]:
        relation = []
        if project.project_manager_id == user.id:
            relation.append("Project Manager")
        if project.scrum_master_id == user.id:
            relation.append("Scrum Master")
        if project.assigned_to.filter(id=user.id).exists():
            relation.append("Member")

        allocation = actual_allocations.get(project.id, {})
        project_lines.append(
            "- {name} ({abbr}) | status: {status} | role: {role} | "
            "start: {start} | end: {end} | this month billable: {billable}h | "
            "actual allocation this month: {allocation}%".format(
                name=project.name,
                abbr=project.abbreviation or "N/A",
                status=project.status,
                role=", ".join(relation) or "N/A",
                start=project.starter_at.date() if project.starter_at else "N/A",
                end=project.end_date or "N/A",
                billable=allocation.get("billable_hours", "0"),
                allocation=allocation.get("allocation_percent_this_month", "0"),
            )
        )

    forecast_project_lines = []
    for project in forecast_projects[:12]:
        relation = []
        if project.project_manager_id == user.id:
            relation.append("Project Manager")
        if project.scrum_master_id == user.id:
            relation.append("Scrum Master")
        if project.assigned_to.filter(id=user.id).exists():
            relation.append("Member")

        forecast_project_lines.append(
            "- {name} ({abbr}) | status: {status} | role: {role} | start: {start} | end: {end}".format(
                name=project.name,
                abbr=project.abbreviation or "N/A",
                status=project.status,
                role=", ".join(relation) or "N/A",
                start=format_date(project.starter_at),
                end=project.end_date or "N/A",
            )
        )

    forecast_allocations = (
        ForecastAllocation.objects
        .filter(
            forecast_project_member__employee=user,
            forecast_end_date__gte=month_start,
            forecast_start_date__lte=month_end,
        )
        .select_related("forecast_project_member__project")
        .order_by("-created_at")[:8]
    )
    forecast_lines = [
        "- {project} | {start} to {end} | billable hours: {hours} | allocation: {pct}%".format(
            project=allocation.forecast_project_member.project.name,
            start=allocation.forecast_start_date,
            end=allocation.forecast_end_date,
            hours=allocation.forecast_billable_hours,
            pct=allocation.forecast_allocation_percentage,
        )
        for allocation in forecast_allocations
    ]

    leave_types = LeaveType.objects.filter(isActive=True).order_by("name")
    leave_rule_lines = [
        "- {name}: min {min_days} day(s), max {max_days} day(s), notice {notice} day(s), approvers: {first} -> {second} -> {final}".format(
            name=leave_type.name,
            min_days=leave_type.minDays,
            max_days=leave_type.maxDays,
            notice=leave_type.noticePeriod,
            first=leave_type.firstApprover,
            second=leave_type.secondApprover,
            final=leave_type.finalApprover,
        )
        for leave_type in leave_types
    ]

    recent_leaves = (
        Leave.objects
        .filter(user=user)
        .select_related("type")
        .order_by("-created_at")[:8]
    )
    leave_request_lines = [
        "- {leave_id} | {type_name} | {start} to {end} | {days} day(s) | status: {status} | recovery used: {recovery}".format(
            leave_id=leave.leave_id or "N/A",
            type_name=leave.type.name,
            start=leave.leave_start,
            end=leave.leave_end,
            days=leave.number_of_days,
            status=leave.effective_status,
            recovery="yes" if leave.use_recovery_balance else "no",
        )
        for leave in recent_leaves
    ]

    wr_settings = WorkRemoteSettings.objects.first()
    wr_balance = get_available_balance(user)
    recent_tts = TT.objects.filter(user=user).order_by("-created_at")[:8]
    tt_request_lines = [
        "- WR-{seq} | {start} to {end} | {days} day(s) | {remote_type} | {day_type} | status: {status}".format(
            seq=tt.sequence_number or "N/A",
            start=tt.tt_start,
            end=tt.tt_end,
            days=tt.number_of_days,
            remote_type=tt.remote_type,
            day_type=tt.day_type,
            status=tt.status,
        )
        for tt in recent_tts
    ]

    exit_settings = ExitSettings.objects.filter(isActive=True).first()
    recent_exits = Exit.objects.filter(user=user).order_by("-created_at")[:8]
    exit_request_lines = [
        "- {exit_id} | {date} {start}-{end} | {duration}h | status: {status}".format(
            exit_id=exit_request.exit_id or "N/A",
            date=exit_request.exit_date,
            start=exit_request.exit_start_time,
            end=exit_request.exit_end_time,
            duration=exit_request.duration_hours,
            status=exit_request.effective_status,
        )
        for exit_request in recent_exits
    ]

    attendance_rows = (
        Attendance.objects
        .filter(employee=user, date__gte=month_start, date__lte=month_end)
        .order_by("-date")[:12]
    )
    attendance_lines = [
        "- {date}: {status}{comment}".format(
            date=row.date,
            status=row.status,
            comment=f" ({row.comment})" if row.comment else "",
        )
        for row in attendance_rows
    ]

    return """Authenticated employee context:
- Name: {first_name} {last_name}
- Email: {email}
- Position: {position}
- Role: {role}
- Leave balance: {leave_balance} days
- Recovery balance: {recovery_balance} days
- Exit authorization balance: {exit_balance} hours
- Current month: {month_start} to {month_end}
- Current month normal capacity: {capacity} hours
- TT / Work Remote available balance: {wr_balance} day(s)

Leave rules from app settings:
{leave_rules}

Recent leave requests:
{leave_requests}

Work remote / TT rules from app settings:
- Default days per week: {wr_default_days}
- Rollover policy: {wr_rollover}
- Max consecutive days: {wr_max_consecutive}
- Submission deadline: {wr_deadline_day} at {wr_deadline_time}
- Emergency deadline: {wr_emergency_deadline}
- Emergency reason required: {wr_emergency_reason}

Recent work remote / TT requests:
{tt_requests}

Exit authorization rules from app settings:
- Monthly quota: {exit_monthly_quota} hour(s)
- Min duration per exit: {exit_min_duration} minute(s)
- Max duration per exit: {exit_max_duration} hour(s)
- Required reason: {exit_required_reason}
- Auto decline on quota exceeded: {exit_auto_decline}
- Rollover unused hours: {exit_rollover}
- Approvers: {exit_first_approver} -> {exit_second_approver} -> {exit_final_approver}

Recent exit authorization requests:
{exit_requests}

Real projects:
{projects}

Forecast projects:
{forecast_projects}

Forecast allocations for this employee:
{forecast_allocations}

Current month attendance records:
{attendance}
""".format(
        first_name=user.firstname or "",
        last_name=user.lastname or "",
        email=user.email,
        position=user.position or "N/A",
        role=user.role.name if user.role else "N/A",
        leave_balance=user.leave_balance,
        recovery_balance=user.recovery_balance,
        exit_balance=user.exit_balance,
        month_start=month_start,
        month_end=month_end,
        capacity=monthly_capacity,
        wr_balance=wr_balance,
        leave_rules=summarize_queryset(leave_rule_lines, "No active leave rule found."),
        leave_requests=summarize_queryset(leave_request_lines, "No leave request found for this user."),
        wr_default_days=wr_settings.default_days_per_week if wr_settings else "N/A",
        wr_rollover=wr_settings.rollover_policy if wr_settings else "N/A",
        wr_max_consecutive=wr_settings.max_consecutive_days if wr_settings else "N/A",
        wr_deadline_day=wr_settings.submission_deadline_day if wr_settings else "N/A",
        wr_deadline_time=wr_settings.submission_deadline_time if wr_settings else "N/A",
        wr_emergency_deadline=wr_settings.emergency_wr_deadline if wr_settings else "N/A",
        wr_emergency_reason=wr_settings.require_reason_emergency if wr_settings else "N/A",
        tt_requests=summarize_queryset(tt_request_lines, "No work remote request found for this user."),
        exit_monthly_quota=exit_settings.monthlyQuota if exit_settings else "N/A",
        exit_min_duration=exit_settings.minDurationPerExit if exit_settings else "N/A",
        exit_max_duration=exit_settings.maxDurationPerExit if exit_settings else "N/A",
        exit_required_reason=exit_settings.requiredReason if exit_settings else "N/A",
        exit_auto_decline=exit_settings.autoDeclineOnQuotaExceeded if exit_settings else "N/A",
        exit_rollover=exit_settings.rolloverUnusedHours if exit_settings else "N/A",
        exit_first_approver=exit_settings.firstApprover if exit_settings else "N/A",
        exit_second_approver=exit_settings.secondApprover if exit_settings else "N/A",
        exit_final_approver=exit_settings.finalApprover if exit_settings else "N/A",
        exit_requests=summarize_queryset(exit_request_lines, "No exit authorization request found for this user."),
        projects=summarize_queryset(project_lines, "No real project found for this user."),
        forecast_projects=summarize_queryset(forecast_project_lines, "No forecast project found for this user."),
        forecast_allocations=summarize_queryset(forecast_lines, "No forecast allocation found for this user."),
        attendance=summarize_queryset(attendance_lines, "No attendance record found for this user this month."),
    )


def save_chat_history(session_id, user_message, bot_answer):
    ChatHistory.objects.create(
        session_id=session_id,
        role="user",
        message=user_message,
    )
    ChatHistory.objects.create(
        session_id=session_id,
        role="bot",
        message=bot_answer,
    )


@csrf_exempt
@require_http_methods(["POST"])
def chat(request):
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)

    user_message = data.get("message", "").strip()
    session_id = data.get("session_id", str(uuid.uuid4()))

    if not user_message:
        return JsonResponse({"error": "Message is empty"}, status=400)

    try:
        history = list(ChatHistory.objects.filter(
            session_id=session_id
        ).order_by("-created_at")[:10])
        history.reverse()

        conversation = ""
        for msg in history:
            if msg.role == "user":
                conversation += f"Employee: {msg.message}\n"
            else:
                conversation += f"Zumi: {msg.message}\n"

        relevant_context = retrieve_relevant_context(user_message)
        full_prompt = f"""{SYSTEM_PROMPT}

Official company document excerpts:
---
{relevant_context}
---

Previous conversation:
{conversation}

Current question: {user_message}

Answer as Zumi:"""

        if client is None:
            return JsonResponse({
                "error": "Gemini is not configured.",
                "details": "Set GEMINI_API_KEY and install a supported Gemini SDK.",
            }, status=503)

        try:
            bot_answer = generate_gemini_answer(full_prompt)
        except Exception as gemini_error:
            return build_gemini_error_response(gemini_error)

        if not bot_answer or not bot_answer.strip():
            return JsonResponse({
                "error": "Gemini returned an empty answer.",
                "source": "gemini",
            }, status=502)

        save_chat_history(session_id, user_message, bot_answer)

        return JsonResponse({
            "answer": bot_answer,
            "session_id": session_id,
            "source": "gemini",
            "model": GEMINI_MODEL,
        })

    except Exception as error:
        return JsonResponse({"error": str(error)}, status=500)


@require_http_methods(["GET"])
def gemini_status(request):
    return JsonResponse({
        "configured": client is not None,
        "source": "gemini" if client is not None else None,
        "sdk": gemini_sdk,
        "model": GEMINI_MODEL,
        "api_key_loaded": bool(GEMINI_API_KEY),
    })


@require_http_methods(["GET"])
def gemini_ping(request):
    if client is None:
        return JsonResponse({
            "ok": False,
            "error": "Gemini is not configured.",
            "api_key_loaded": bool(GEMINI_API_KEY),
            "sdk": gemini_sdk,
            "model": GEMINI_MODEL,
        }, status=503)

    try:
        answer = generate_gemini_answer("Reply with only this word: OK")
    except Exception as gemini_error:
        return build_gemini_error_response(gemini_error)

    return JsonResponse({
        "ok": bool(answer and answer.strip()),
        "answer": answer.strip() if answer else "",
        "source": "gemini",
        "sdk": gemini_sdk,
        "model": GEMINI_MODEL,
    })


@api_view(["GET", "POST"])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def conversations(request):
    if request.method == "GET":
        qs = (
            ChatConversation.objects
            .filter(user=request.user, is_archived=False)
            .prefetch_related("messages")
        )
        return JsonResponse({
            "conversations": [serialize_conversation(conversation) for conversation in qs]
        })

    title = request.data.get("title") or "New conversation"
    conversation = ChatConversation.objects.create(
        user=request.user,
        title=title[:120],
    )
    return JsonResponse(serialize_conversation(conversation), status=201)


@api_view(["GET", "PATCH", "DELETE"])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def conversation_detail(request, conversation_id):
    try:
        conversation = ChatConversation.objects.get(
            id=conversation_id,
            user=request.user,
            is_archived=False,
        )
    except ChatConversation.DoesNotExist:
        return JsonResponse({"error": "Conversation not found."}, status=404)

    if request.method == "GET":
        return JsonResponse({
            "conversation": serialize_conversation(conversation),
            "messages": [
                serialize_message(message)
                for message in conversation.messages.all()
            ],
        })

    if request.method == "DELETE":
        conversation.is_archived = True
        conversation.save(update_fields=["is_archived", "updated_at"])
        return JsonResponse({"deleted": True})

    update_fields = ["updated_at"]
    if "title" in request.data:
        conversation.title = (request.data.get("title") or "New conversation")[:120]
        update_fields.append("title")
    if "is_pinned" in request.data:
        conversation.is_pinned = bool(request.data.get("is_pinned"))
        update_fields.append("is_pinned")

    conversation.save(update_fields=update_fields)
    return JsonResponse(serialize_conversation(conversation))


@api_view(["PATCH", "DELETE"])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def conversation_message_detail(request, conversation_id, message_id):
    try:
        conversation = ChatConversation.objects.get(
            id=conversation_id,
            user=request.user,
            is_archived=False,
        )
    except ChatConversation.DoesNotExist:
        return JsonResponse({"error": "Conversation not found."}, status=404)

    try:
        message = ChatMessage.objects.get(
            id=message_id,
            conversation=conversation,
        )
    except ChatMessage.DoesNotExist:
        return JsonResponse({"error": "Message not found."}, status=404)

    if request.method == "DELETE":
        deleted_after = ChatMessage.objects.filter(
            conversation=conversation,
            created_at__gte=message.created_at,
        ).count()
        ChatMessage.objects.filter(
            conversation=conversation,
            created_at__gte=message.created_at,
        ).delete()
        conversation.save(update_fields=["updated_at"])
        return JsonResponse({
            "deleted": True,
            "deleted_messages_count": deleted_after,
            "conversation": serialize_conversation(conversation),
        })

    if message.role != ChatMessage.ROLE_USER:
        return JsonResponse({
            "error": "Only employee messages can be edited.",
        }, status=400)

    new_content = (request.data.get("content") or "").strip()
    if not new_content:
        return JsonResponse({"error": "Message content is empty."}, status=400)

    deleted_after = ChatMessage.objects.filter(
        conversation=conversation,
        created_at__gt=message.created_at,
    ).count()
    ChatMessage.objects.filter(
        conversation=conversation,
        created_at__gt=message.created_at,
    ).delete()

    message.content = new_content
    message.is_edited = True
    message.save(update_fields=["content", "is_edited", "updated_at"])

    if client is None:
        conversation.save(update_fields=["updated_at"])
        return JsonResponse({
            "message": serialize_message(message),
            "conversation": serialize_conversation(conversation),
            "deleted_messages_after_edit": deleted_after,
            "assistant_error": "Gemini is not configured.",
        })

    relevant_context = retrieve_relevant_context(new_content)
    user_context = build_user_context(request.user)
    previous_messages = conversation.messages.order_by("-created_at")[:12]
    previous_messages = list(previous_messages)
    previous_messages.reverse()

    conversation_text = "\n".join(
        f"{'Employee' if item.role == ChatMessage.ROLE_USER else 'Zumi'}: {item.content}"
        for item in previous_messages
    )

    full_prompt = f"""{SYSTEM_PROMPT}

Personal employee data from ZUM Portal:
---
{user_context}
---

Official company document excerpts:
---
{relevant_context}
---

Previous conversation:
{conversation_text}

Current edited question: {new_content}

Answer as Zumi. Use the employee context when the user asks about their own balance, projects, role, allocation, timesheets, or profile. Do not reveal data about other employees."""

    try:
        bot_answer = generate_gemini_answer(full_prompt)
    except Exception as gemini_error:
        return build_gemini_error_response(gemini_error)

    if not bot_answer or not bot_answer.strip():
        return JsonResponse({
            "error": "Gemini returned an empty answer.",
            "source": "gemini",
            "model": GEMINI_MODEL,
        }, status=502)

    bot_message = ChatMessage.objects.create(
        conversation=conversation,
        role=ChatMessage.ROLE_ASSISTANT,
        content=bot_answer,
        source="gemini",
    )

    return JsonResponse({
        "message": serialize_message(message),
        "assistant_message": serialize_message(bot_message),
        "conversation": serialize_conversation(conversation),
        "deleted_messages_after_edit": deleted_after,
        "answer": bot_answer,
        "source": "gemini",
        "model": GEMINI_MODEL,
    })


@api_view(["POST"])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def conversation_chat(request, conversation_id):
    try:
        conversation = ChatConversation.objects.get(
            id=conversation_id,
            user=request.user,
            is_archived=False,
        )
    except ChatConversation.DoesNotExist:
        return JsonResponse({"error": "Conversation not found."}, status=404)

    user_message = (request.data.get("message") or "").strip()
    if not user_message:
        return JsonResponse({"error": "Message is empty"}, status=400)

    if client is None:
        return JsonResponse({
            "error": "Gemini is not configured.",
            "details": "Set GEMINI_API_KEY and install a supported Gemini SDK.",
        }, status=503)

    relevant_context = retrieve_relevant_context(user_message)
    user_context = build_user_context(request.user)
    previous_messages = conversation.messages.order_by("-created_at")[:12]
    previous_messages = list(previous_messages)
    previous_messages.reverse()

    conversation_text = "\n".join(
        f"{'Employee' if message.role == ChatMessage.ROLE_USER else 'Zumi'}: {message.content}"
        for message in previous_messages
    )

    full_prompt = f"""{SYSTEM_PROMPT}

Personal employee data from ZUM Portal:
---
{user_context}
---

Official company document excerpts:
---
{relevant_context}
---

Previous conversation:
{conversation_text}

Current question: {user_message}

Answer as Zumi. Use the employee context when the user asks about their own balance, projects, role, allocation, timesheets, or profile. Do not reveal data about other employees."""

    ChatMessage.objects.create(
        conversation=conversation,
        role=ChatMessage.ROLE_USER,
        content=user_message,
        source="user",
    )

    try:
        bot_answer = generate_gemini_answer(full_prompt)
    except Exception as gemini_error:
        return build_gemini_error_response(gemini_error)

    if not bot_answer or not bot_answer.strip():
        return JsonResponse({
            "error": "Gemini returned an empty answer.",
            "source": "gemini",
            "model": GEMINI_MODEL,
        }, status=502)

    bot_message = ChatMessage.objects.create(
        conversation=conversation,
        role=ChatMessage.ROLE_ASSISTANT,
        content=bot_answer,
        source="gemini",
    )

    if conversation.title == "New conversation":
        conversation.title = build_conversation_title(user_message)
        conversation.save(update_fields=["title", "updated_at"])
    else:
        conversation.save(update_fields=["updated_at"])

    return JsonResponse({
        "answer": bot_answer,
        "message": serialize_message(bot_message),
        "conversation": serialize_conversation(conversation),
        "source": "gemini",
        "model": GEMINI_MODEL,
    })
