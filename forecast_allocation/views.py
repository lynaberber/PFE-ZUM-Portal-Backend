from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from django.db.models import Avg, Sum
from django.utils import timezone
from datetime import date, timedelta
from calendar import monthrange
import calendar
from collections import defaultdict

from .models import ForecastAllocation, calculate_working_days
from .models import ForecastProject , ForecastProjectMember
from .serializers import (
    ForecastAllocationSerializer,
    GetForecastAllocationSerializer,
    GetForecastAllocationByProjectSerializer,
    GetForecastAllocationByEmployeeSerializer,
    ForecastProjectShortSerializer,
)
from authentication.models import User
from authentication.serializers import userSerializerWithImage


# ─── Variance helpers ─────────────────────────────────────────────────────────

def get_variance_status(variance_pct: float) -> dict:
    if variance_pct > 0:
        return {"status": "Underestimated", "color": "blue",
                "suggested_action": "Actual allocation exceeds forecast. Review workload."}
    elif variance_pct >= -10:
        return {"status": "On Track", "color": "green",
                "suggested_action": "Within acceptable deviation range."}
    elif variance_pct >= -16:
        return {"status": "Moderate Gap", "color": "yellow",
                "suggested_action": "Monitor closely and adjust if necessary."}
    elif variance_pct >= -25:
        return {"status": "Severe Gap", "color": "orange",
                "suggested_action": "Investigate resource engagement."}
    else:
        return {"status": "Critical Deviation", "color": "red",
                "suggested_action": "Immediate action required."}


# ─── CRUD ─────────────────────────────────────────────────────────────────────

class ForecastAllocationListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return ForecastAllocation.objects.select_related(
            "forecast_project_member__employee",
            "forecast_project_member__project",
        ).all()

    def get_serializer_class(self):
        if self.request.method == "POST":
            return ForecastAllocationSerializer
        return GetForecastAllocationSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = serializer.save()
        return Response(
            GetForecastAllocationSerializer(instance).data,
            status=status.HTTP_201_CREATED,
        )


class ForecastAllocationDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated]
    queryset = ForecastAllocation.objects.select_related(
        "forecast_project_member__employee",
        "forecast_project_member__project",
    )

    def get_serializer_class(self):
        if self.request.method in ["PUT", "PATCH"]:
            return ForecastAllocationSerializer
        return GetForecastAllocationSerializer

    def update(self, request, *args, **kwargs):
        instance     = self.get_object()
        role         = getattr(getattr(request.user, 'role', None), 'name', None)
        is_admin     = role == 'Admin'
        is_converted = (
            instance.forecast_project_member.project.status
            == ForecastProject.STATUS_CONVERTED
        )

        if not is_admin and is_converted:
            return Response(
                {'detail': 'You do not have permission to edit allocations on a converted project.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        partial    = kwargs.pop("partial", False)
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        instance   = serializer.save()
        return Response(GetForecastAllocationSerializer(instance).data)


class ForecastAllocationByProjectView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = GetForecastAllocationByProjectSerializer

    def get_queryset(self):
        return (ForecastAllocation.objects
                .filter(forecast_project_member__project_id=self.kwargs["project_id"])
                .select_related(
                    "forecast_project_member__employee",
                    "forecast_project_member__project",
                ))


class ForecastAllocationByEmployeeView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = GetForecastAllocationByEmployeeSerializer

    def get_queryset(self):
        return (ForecastAllocation.objects
                .filter(forecast_project_member__employee_id=self.kwargs["employee_id"])
                .select_related(
                    "forecast_project_member__employee",
                    "forecast_project_member__project",
                ))


# ─── Reference data ───────────────────────────────────────────────────────────

class ProspectProjectsListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ForecastProjectShortSerializer

    def get_queryset(self):
        return ForecastProject.objects.all().order_by("name")


class AllocatableEmployeesListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = userSerializerWithImage

    def get_queryset(self):
        return (User.objects.filter(status="Active")
                .exclude(role__name__in=["Admin", "Resource Manager"])
                .order_by("firstname", "lastname"))


class ProjectEmployeesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        memberships = (
            ForecastProjectMember.objects
            .filter(
                project_id=project_id,
                employee__status='Active',
            )
            .exclude(employee__role__name__in=['Admin', 'Resource Manager'])
            .select_related('employee', 'employee__role')
            .order_by('employee__firstname', 'employee__lastname')
        )

        result = []
        for m in memberships:
            emp = m.employee
            result.append({
                'forecast_project_member_id': m.id,
                'id':               emp.id,
                'firstname':        emp.firstname,
                'lastname':         emp.lastname,
                'position':         getattr(emp, 'position', '') or '',
                'project_position': m.position or '',
                'profile_photo':    request.build_absolute_uri(emp.profile_photo.url) if emp.profile_photo else None,
            })

        return Response(result)


# ─── Normal-hours preview ─────────────────────────────────────────────────────

class NormalHoursPreviewView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        start = request.data.get("forecast_start_date")
        end   = request.data.get("forecast_end_date")
        if not start or not end:
            return Response({"error": "Start and end dates are required."},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            from datetime import datetime
            start_date = datetime.strptime(start, "%Y-%m-%d").date()
            end_date   = datetime.strptime(end,   "%Y-%m-%d").date()
        except ValueError:
            return Response({"error": "Invalid date format (YYYY-MM-DD required)."},
                            status=status.HTTP_400_BAD_REQUEST)
        if end_date < start_date:
            return Response({"error": "End date must be after start date."},
                            status=status.HTTP_400_BAD_REQUEST)
        working_days = calculate_working_days(start_date, end_date)
        return Response({"working_days": working_days, "normal_hours": working_days * 8})


# ─── Global Overview ──────────────────────────────────────────────────────────

class ForecastGlobalOverviewView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        month      = int(request.query_params.get("month", date.today().month))
        year       = int(request.query_params.get("year",  date.today().year))
        project_id = request.query_params.get("project_id")

        _, last_day = monthrange(year, month)
        month_start = date(year, month, 1)
        month_end   = date(year, month, last_day)

        monthly_wd           = calculate_working_days(month_start, month_end)
        monthly_normal_hours = monthly_wd * 8

        qs = (ForecastAllocation.objects
              .filter(forecast_start_date__lte=month_end,
                      forecast_end_date__gte=month_start)
              .select_related("forecast_project_member__employee",
                              "forecast_project_member__project"))
        if project_id:
            qs = qs.filter(forecast_project_member__project_id=project_id)

        emp_map: dict = defaultdict(list)
        for alloc in qs:
            emp_map[alloc.forecast_project_member.employee_id].append(alloc)

        rows          = []
        total_bill    = 0.0
        active_projs: set = set()

        for emp_id, allocs in emp_map.items():
            emp            = allocs[0].forecast_project_member.employee
            forecast_hours = 0.0
            projects       = []

            for a in allocs:
                eff_start  = max(a.forecast_start_date, month_start)
                eff_end    = min(a.forecast_end_date,   month_end)
                overlap_wd = calculate_working_days(eff_start, eff_end)
                total_wd   = calculate_working_days(a.forecast_start_date,
                                                    a.forecast_end_date)
                prorated   = (float(a.forecast_billable_hours) * overlap_wd / total_wd
                              if total_wd > 0 else 0.0)
                forecast_hours += prorated

                proj = a.forecast_project_member.project
                active_projs.add(proj.id)
                alloc_pct = (round(prorated / (overlap_wd * 8) * 100, 2)
                             if overlap_wd > 0 else 0.0)
                projects.append({
                    "id":            proj.id,
                    "name":          proj.name,
                    "abbreviation":  proj.abbreviation,
                    "allocationPct": alloc_pct,
                    "startDate":     str(a.forecast_start_date),
                    "endDate":       str(a.forecast_end_date),
                })

            utilization = (round(forecast_hours / monthly_normal_hours * 100, 2)
                           if monthly_normal_hours > 0 else 0.0)
            total_bill += forecast_hours

            rows.append({
                "employeeId":    emp.id,
                "firstname":     emp.firstname,
                "lastname":      emp.lastname,
                "position":      (allocs[0].forecast_project_member.position
                                  or getattr(emp, "position", None) or "—"),
                "profile_photo": request.build_absolute_uri(emp.profile_photo.url) if emp.profile_photo else None,
                "projects":      projects,
                "normalHours":   monthly_normal_hours,
                "billableHours": round(forecast_hours, 2),
                "utilization":   utilization,
                "earliestStart": str(min(a.forecast_start_date for a in allocs)),
                "latestEnd":     str(max(a.forecast_end_date   for a in allocs)),
            })

        active_members_qs = (
            ForecastProjectMember.objects
            .filter(
                project__starter_at__lte=month_end,   # project started on/before month end
                project__end_date__gte=month_start,   # project ends on/after month start
            )
            .select_related("employee", "project")
        )
        if project_id:
            active_members_qs = active_members_qs.filter(project_id=project_id)

        # Group by employee so we collect all their active projects
        emp_projects: dict[int, list] = defaultdict(list)
        for m in active_members_qs:
            emp_projects[m.employee_id].append(m)

        for emp_id, memberships in emp_projects.items():
            if emp_id in emp_map:
                continue  

            emp = memberships[0].employee
            proj_list = []
            for m in memberships:
                active_projs.add(m.project.id)
                proj_list.append({
                    "id":            m.project.id,
                    "name":          m.project.name,
                    "abbreviation":  m.project.abbreviation,
                    "allocationPct": 0.0,
                    "startDate":     str(m.project.starter_at),
                    "endDate":       str(m.project.end_date),
                })

            rows.append({
                "employeeId":    emp.id,
                "firstname":     emp.firstname,
                "lastname":      emp.lastname,
                "position":      memberships[0].position or getattr(emp, "position", None) or "—",
                "profile_photo": request.build_absolute_uri(emp.profile_photo.url) if emp.profile_photo else None,
                "projects":      proj_list,
                "normalHours":   monthly_normal_hours,
                "billableHours": 0.0,
                "utilization":   0.0,
                "earliestStart": str(min(m.project.starter_at for m in memberships)),
                "latestEnd":     str(max(m.project.end_date   for m in memberships)),
            })

        avg_util = (round(sum(r["utilization"] for r in rows) / len(rows), 1)
                    if rows else 0)

        return Response({
            "rows": rows,
            "summary": {
                "totalEmployees": len(rows),
                "avgUtilization": avg_util,
                "totalBillable":  round(total_bill, 1),
                "activeProjects": len(active_projs),
            },
        })


class ForecastByProjectDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        month = int(request.query_params.get("month", date.today().month))
        year  = int(request.query_params.get("year",  date.today().year))

        try:
            project = ForecastProject.objects.get(pk=project_id)
        except ForecastProject.DoesNotExist:
            return Response({"error": "Project not found."}, status=404)

        _, last_day = monthrange(year, month)
        month_start = date(year, month, 1)
        month_end   = date(year, month, last_day)

        allocs = (ForecastAllocation.objects
                  .filter(forecast_project_member__project_id=project_id,
                          forecast_start_date__lte=month_end,
                          forecast_end_date__gte=month_start)
                  .select_related("forecast_project_member__employee",
                                  "forecast_project_member__project"))

        rows           = []
        total_normal   = 0.0
        total_forecast = 0.0

        for a in allocs:
            emp = a.forecast_project_member.employee

            eff_start  = max(a.forecast_start_date, month_start)
            eff_end    = min(a.forecast_end_date,   month_end)
            overlap_wd = calculate_working_days(eff_start, eff_end)
            total_wd   = calculate_working_days(a.forecast_start_date,
                                                a.forecast_end_date)

            normal_h   = overlap_wd * 8
            forecast_h = (float(a.forecast_billable_hours) * overlap_wd / total_wd
                          if total_wd > 0 else 0.0)
            alloc_pct  = (round(forecast_h / normal_h * 100, 2)
                          if normal_h > 0 else 0.0)

            total_normal   += normal_h
            total_forecast += forecast_h

            rows.append({
                "allocationId":            a.id,
                "forecastProjectMemberId": a.forecast_project_member.id,
                "employeeId":              emp.id,
                "firstname":               emp.firstname,
                "lastname":                emp.lastname,
                "position":                a.forecast_project_member.position or "—",
                "profile_photo":           request.build_absolute_uri(emp.profile_photo.url) if emp.profile_photo else None,
                "allocationPct":           alloc_pct,
                "normalHours":             round(normal_h,   2),
                "billableHours":           round(forecast_h, 2),
                "startDate":               str(a.forecast_start_date),
                "endDate":                 str(a.forecast_end_date),
                "fullStartDate":           str(a.forecast_start_date),
                "fullEndDate":             str(a.forecast_end_date),
                "fullBillableHours":       float(a.forecast_billable_hours),
            })

        proj_alloc_pct = (round(total_forecast / total_normal * 100, 1)
                          if total_normal > 0 else 0.0)

        return Response({
            "projectName":      project.name,
            "projectAbbr":      project.abbreviation,
            "projectStatus":    project.status,
            "memberCount":      len(rows),
            "projectStartDate": str(project.starter_at) if project.starter_at else "",
            "projectEndDate":   str(project.end_date)   if project.end_date   else "",
            "rows":             rows,
            "totals": {
                "allocationPct": proj_alloc_pct,
                "normalHours":   round(total_normal,   1),
                "billable":      round(total_forecast, 1),
            },
        })


class ForecastMonthlyCalendarView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        employee_id = request.query_params.get("employee_id")
        month       = int(request.query_params.get("month", date.today().month))
        year        = int(request.query_params.get("year",  date.today().year))

        if not employee_id:
            return Response({"error": "employee_id is required."}, status=400)

        _, last_day = monthrange(year, month)
        month_start = date(year, month, 1)
        month_end   = date(year, month, last_day)

        monthly_wd           = calculate_working_days(month_start, month_end)
        monthly_normal_hours = monthly_wd * 8

        allocs = (ForecastAllocation.objects
                  .filter(forecast_project_member__employee_id=employee_id,
                          forecast_start_date__lte=month_end,
                          forecast_end_date__gte=month_start)
                  .select_related("forecast_project_member__project"))

        HOLIDAYS = {(1,1),(3,20),(5,1),(7,25),(12,17)}
        day_map: dict       = defaultdict(list)
        total_forecast      = 0.0
        seen_projects       = {}
        allocated_days: set = set()

        for alloc in allocs:
            eff_start = max(alloc.forecast_start_date, month_start)
            eff_end   = min(alloc.forecast_end_date,   month_end)
            total_wd  = calculate_working_days(alloc.forecast_start_date,
                                               alloc.forecast_end_date)
            if total_wd == 0:
                continue
            daily_h = float(alloc.forecast_billable_hours) / total_wd

            proj = alloc.forecast_project_member.project
            seen_projects[proj.id] = {
                "id": proj.id, "name": proj.name, "abbreviation": proj.abbreviation
            }

            current = eff_start
            while current <= eff_end:
                is_wknd    = current.weekday() >= 5
                is_holiday = (current.month, current.day) in HOLIDAYS
                if not is_wknd and not is_holiday:
                    day_map[current.day].append({
                        "projectAbbr": proj.abbreviation,
                        "projectName": proj.name,
                        "projectID":   proj.id,
                        "hours":       round(daily_h, 1),
                    })
                    total_forecast += daily_h
                    allocated_days.add(current)
                current += timedelta(days=1)

        forecast_wd = len(allocated_days)
        alloc_pct   = (round(total_forecast / monthly_normal_hours * 100, 2)
                       if monthly_normal_hours > 0 else 0.0)

        calendar_days = []
        for d in range(1, last_day + 1):
            day_date   = date(year, month, d)
            is_weekend = day_date.weekday() >= 5
            is_holiday = (day_date.month, day_date.day) in HOLIDAYS
            calendar_days.append({
                "day":       d,
                "isWeekend": is_weekend or is_holiday,
                "entries":   day_map.get(d, []),
            })

        emp_name = ""
        try:
            emp      = User.objects.get(pk=employee_id)
            emp_name = f"{emp.firstname} {emp.lastname}"
        except User.DoesNotExist:
            pass

        return Response({
            "employeeName":        emp_name,
            "calendarDays":        calendar_days,
            "totalBillable":       round(total_forecast, 2),
            "normalHours":         monthly_normal_hours,
            "workingDays":         monthly_wd,
            "forecastWorkingDays": forecast_wd,
            "allocationPct":       alloc_pct,
            "projects":            list(seen_projects.values()),
        })


# ─── Legacy month-filter view ─────────────────────────────────────────────────

class ForecastAllocationByMonthView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class   = GetForecastAllocationSerializer

    def get_queryset(self):
        year  = int(self.kwargs["year"])
        month = int(self.kwargs["month"])
        _, last_day = monthrange(year, month)
        return (ForecastAllocation.objects
                .filter(forecast_start_date__lte=date(year, month, last_day),
                        forecast_end_date__gte=date(year, month, 1))
                .select_related(
                    "forecast_project_member__employee",
                    "forecast_project_member__project",
                ))


# ─── Allocation Insights ──────────────────────────────────────────────────────

def get_actual_allocation_pct(employee_ids: list, year: int, month: int) -> float:
    if not employee_ids:
        return 0.0

    from timesheets.models import Timesheet

    records = (
        Timesheet.objects
        .filter(
            employee_id__in=employee_ids,
            date__year=year,
            date__month=month,
        )
        .values('employee_id')
        .annotate(total_billable=Sum('billablehours'))
    )

    if not records:
        return 0.0

    _, last_day = monthrange(year, month)
    month_start = date(year, month, 1)
    month_end   = date(year, month, last_day)
    working_days = calculate_working_days(month_start, month_end)
    normal_hours = working_days * 8

    if normal_hours == 0:
        return 0.0

    pct_values = [
        round(float(r['total_billable']) / normal_hours * 100, 2)
        for r in records
    ]

    employees_with_timesheets = {r['employee_id'] for r in records}
    for emp_id in employee_ids:
        if emp_id not in employees_with_timesheets:
            pct_values.append(0.0)

    return round(sum(pct_values) / len(pct_values), 2)


class AllocationInsightsCompareView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        year        = int(request.query_params.get("year", date.today().year))
        employee_id = request.query_params.get("employee_id")

        results = []

        for month_num in range(1, 13):
            _, last_day  = monthrange(year, month_num)
            month_start  = date(year, month_num, 1)
            month_end    = date(year, month_num, last_day)
            monthly_wd   = calculate_working_days(month_start, month_end)
            normal_hours = monthly_wd * 8

            # ── FORECAST % ────────────────────────────────────────────────
            forecast_qs = ForecastAllocation.objects.filter(
                forecast_start_date__lte=month_end,
                forecast_end_date__gte=month_start,
            ).select_related("forecast_project_member__employee")

            if employee_id:
                forecast_qs = forecast_qs.filter(
                    forecast_project_member__employee_id=employee_id
                )

            emp_forecast: dict[int, float] = {}
            for alloc in forecast_qs:
                emp_id     = alloc.forecast_project_member.employee_id
                eff_start  = max(alloc.forecast_start_date, month_start)
                eff_end    = min(alloc.forecast_end_date,   month_end)
                overlap_wd = calculate_working_days(eff_start, eff_end)
                total_wd   = calculate_working_days(
                    alloc.forecast_start_date, alloc.forecast_end_date
                )
                prorated = (
                    float(alloc.forecast_billable_hours) * overlap_wd / total_wd
                    if total_wd > 0 else 0.0
                )
                emp_forecast[emp_id] = emp_forecast.get(emp_id, 0.0) + prorated

            forecast_pcts = [
                round(hours / normal_hours * 100, 2)
                for hours in emp_forecast.values()
            ] if normal_hours > 0 else []

            avg_forecast = round(
                sum(forecast_pcts) / len(forecast_pcts), 2
            ) if forecast_pcts else 0.0

            # ── ACTUAL % ──────────────────────────────────────────────────
            from timesheets.models import Timesheet

            timesheet_qs = Timesheet.objects.filter(
                date__year=year,
                date__month=month_num,
            )

            if employee_id:
                timesheet_qs = timesheet_qs.filter(employee_id=employee_id)
            else:
                timesheet_qs = timesheet_qs.filter(
                    employee_id__in=list(emp_forecast.keys())
                )

            emp_actual = {}
            for ts in timesheet_qs.values('employee_id').annotate(
                total_bill=Sum('billablehours'),
            ):
                emp_actual[ts['employee_id']] = float(ts['total_bill'] or 0)

            for eid in emp_forecast:
                if eid not in emp_actual:
                    emp_actual[eid] = 0.0

            actual_pcts = [
                round(hours / normal_hours * 100, 2)
                for hours in emp_actual.values()
            ] if normal_hours > 0 else []

            avg_actual = round(
                sum(actual_pcts) / len(actual_pcts), 2
            ) if actual_pcts else 0.0

            # ── VARIANCE ──────────────────────────────────────────────────
            variance = round(avg_actual - avg_forecast, 2)

            results.append({
                "month":                       calendar.month_abbr[month_num],
                "forecast_allocation_percent": avg_forecast,
                "actual_allocation_percent":   avg_actual,
                "variance_percent":            variance,
                **get_variance_status(variance),
            })

        return Response(results)