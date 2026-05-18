from datetime import datetime
import calendar as _calendar
from collections import defaultdict
from django.forms import ValidationError
from rest_framework.decorators import APIView
from rest_framework.generics import ListAPIView

from authentication.models import User 
from project.models import Project, ProjectMember
from .models import Timesheet
from .serializers import TimesheetSerializer,AddTimesheetSerialzer
from rest_framework.response import Response
from rest_framework import status
from django.db.models.functions import ExtractMonth, ExtractYear
from django.db.models import Sum
from django.conf import settings
from django.db.models import Q
from rest_framework.permissions import IsAuthenticated
from .permissions import CanAddTimesheet,CanChangeTimesheet,CanDeleteTimesheet,CanExportTimesheet,CanImportTimesheet,CanViewTimesheet
from datetime import date, timedelta
from collections import defaultdict

# ── Role constants ─────────────────────────────────────────────────────────
_ALLOCATION_ROLES = {'Admin', 'Resource Manager', 'Talent Manager'}
# Helpers
class EmployeeTimesheetsAPI(APIView):
    permission_classes=[IsAuthenticated]
    def get(self, request, format=None):
        employees = User.objects.filter(role__name__in=["Simple User","Scrum Master","General Manager","Project Manager"])

        month = request.GET.get('month')  # Get the month query parameter
        
        data = []
        for employee in employees:
            profile_photo_url = None
            
            # Check if the employee has a profile photo
            if employee.profile_photo:
                profile_photo_url = request.build_absolute_uri(settings.MEDIA_URL + str(employee.profile_photo))

            projects = Project.objects.filter(Q(assigned_to=employee) | Q(project_manager=employee)| Q(scrum_master=employee)).distinct()
            projects_data = []
            total_billable_hours = 0
            total_not_billable_hours = 0
            timesheets_data = []

            # Get timesheets for the employee
            timesheets = Timesheet.objects.filter(employee=employee )
            
            # Filter timesheets by the specified month
            if month:
                timesheets = timesheets.filter(date__month=month)

            # Collect timesheet data and calculate the sum of hours for each month
            monthly_billable_hours = {}
            monthly_not_billable_hours = {}
            for timesheet in timesheets:
                date_month = timesheet.date.strftime('%Y-%m')
                billable_hours = timesheet.billablehours
                not_billable_hours = timesheet.notbillablehours
                
                # Update monthly totals
                monthly_billable_hours[date_month] = monthly_billable_hours.get(date_month, 0) + billable_hours
                monthly_not_billable_hours[date_month] = monthly_not_billable_hours.get(date_month, 0) + not_billable_hours

                # Collect timesheet data
                timesheets_data.append({
                    'date': timesheet.date,
                    'billablehours': billable_hours,
                    'notbillablehours': not_billable_hours,
                    # Add other fields as needed
                })

            # Collect project data and aggregate hours across all projects for the specified month
            for project in projects:                
                project_billable_hours = timesheets.filter(project=project).aggregate(Sum('billablehours'))['billablehours__sum'] or 0
                project_not_billable_hours = timesheets.filter(project=project).aggregate(Sum('notbillablehours'))['notbillablehours__sum'] or 0

                projects_data.append({
                    'id': project.id,
                    'name': project.name,
                    'abbreviation': project.abbreviation,
                    'starter_at': project.starter_at,
                    'end_date': project.end_date,
                    'total_billable_hours': project_billable_hours,
                    'total_not_billable_hours': project_not_billable_hours
                })
                
                total_billable_hours += project_billable_hours
                total_not_billable_hours += project_not_billable_hours

            data.append({
                'employee': {
                    'id': employee.id,
                    'firstname': employee.firstname,
                    'lastname': employee.lastname,
                    'profile_photo': profile_photo_url,
                    'position': employee.position
                },
                'projects': projects_data,
                'total_billable_hours': total_billable_hours,
                'total_not_billable_hours': total_not_billable_hours,
                'timesheets': timesheets_data,
                'monthly_billable_hours': monthly_billable_hours,
                'monthly_not_billable_hours': monthly_not_billable_hours
            })
        return Response(data, status=status.HTTP_200_OK)

class AllTimesheetsAPI(APIView):
    permission_classes=[IsAuthenticated]
    def get(self, request, format=None):
        timesheets = Timesheet.objects.all()
        serializer = TimesheetSerializer(timesheets, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class TimesheetAPI(APIView):
    permission_classes=[IsAuthenticated]
    def get(self, request, format=None, *args, **kwargs):       
        timesheet_id = self.kwargs.get('id')
        print(timesheet_id)

        if timesheet_id:
            try:
                timesheet = Timesheet.objects.get(id=timesheet_id)

                timesheet_serializer = TimesheetSerializer(timesheet, context={'request': request})
                
                data = timesheet_serializer.data

                return Response(data, status=status.HTTP_200_OK)
            except Timesheet.DoesNotExist:
                return Response({'error': 'Timesheet not found'}, status=status.HTTP_404_NOT_FOUND)

        else:
            print("here all timesheets")
            categories = Timesheet.objects.all()
            serializer = TimesheetSerializer(categories, many=True,context={'request': request})
            return Response(serializer.data, status=status.HTTP_200_OK)
        
    def post(self, request, format=None, *args):
        #self.permission_classes = [CanAddTimesheet]
        self.check_permissions(request)
        serializer = AddTimesheetSerialzer(data=request.data)

        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        else:
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
    def put(self, request, id, format=None):
        #self.permission_classes = [CanChangeTimesheet]
        self.check_permissions(request)
        try:
            timesheet = Timesheet.objects.get(id=id)
            serializer = AddTimesheetSerialzer(instance=timesheet, data=request.data)
            if serializer.is_valid():
                serializer.save()
                return Response(serializer.data, status=status.HTTP_200_OK)
            else:
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except Timesheet.DoesNotExist:
            return Response({'error': 'Timesheet not found'}, status=status.HTTP_404_NOT_FOUND)
    
    def delete(self, request, format=None, **kwargs):
        #self.permission_classes = [CanDeleteTimesheet]
        self.check_permissions(request)
        timesheet_id = kwargs.get('id')  # Use kwargs to get the 'id' parameter
        
        try:
            timesheet = Timesheet.objects.get(id=timesheet_id)
            # tasks_deleted = timesheet.tasks.all().delete()  # Delete tasks associated with the timesheet

            timesheet.delete()  # Delete the timesheet
            return Response({'message': 'Timesheet and related tasks deleted successfully'}, status=status.HTTP_204_NO_CONTENT)
        except Timesheet.DoesNotExist:
            return Response({'error': 'Timesheet not found'}, status=status.HTTP_404_NOT_FOUND)
        except:
            return Response({'error': 'Bara laweg aalech'}, status=status.HTTP_404_NOT_FOUND)
class TimesheetListAPIView(ListAPIView):
    permission_classes=[IsAuthenticated]
    serializer_class = TimesheetSerializer

    def get_queryset(self):
        project_id = self.kwargs.get('project_id')
        if project_id:
            return Timesheet.objects.filter(project_id=project_id).order_by('-date', 'employee_id')

class FilteredTimesheetAPIView(ListAPIView):
    permission_classes=[IsAuthenticated]
    serializer_class = TimesheetSerializer
    
    def validate_parameters(self):
        """Validate URL parameters and return first error if any"""
        project_id = self.kwargs.get('project_id')
        employee_id = self.kwargs.get('employee_id')
        month = self.kwargs.get('month')
        year = self.kwargs.get('year')
        
        validated_params = {}
        
        # Validate project_id
        if project_id:
            try:
                validated_params['project_id'] = int(project_id)
            except (ValueError, TypeError):
                return "Invalid project ID format", None
        
        # Validate employee_id
        if employee_id:
            try:
                validated_params['employee_id'] = int(employee_id)
            except (ValueError, TypeError):
                return "Invalid employee ID format", None
        
        # Validate month
        if month:
            try:
                month_int = int(month)
                if not (1 <= month_int <= 12):
                    return "Month must be between 1 and 12", None
                validated_params['month'] = month_int
            except (ValueError, TypeError):
                return "Invalid month format", None
        
        # Validate year
        if year:
            try:
                year_int = int(year)
                if year_int < 2020 or year_int > 2100:
                    return "Year must be between 2020 and 2100", None
                validated_params['year'] = year_int
            except (ValueError, TypeError):
                return "Invalid year format", None
        
        return None, validated_params  # No error, return validated params
    
    def list(self, request, *args, **kwargs):
        # Validate parameters first
        error, validated_params = self.validate_parameters()
        
        if error:
            return Response(error, status=status.HTTP_400_BAD_REQUEST)
        
        # Get queryset with validated parameters
        queryset = self.get_filtered_queryset(validated_params)
        
        # Serialize and return the list directly
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)
    
    def get_filtered_queryset(self, validated_params):
        queryset = Timesheet.objects.select_related('project', 'employee').all()
        
        filters = Q()
        if 'project_id' in validated_params:
            filters &= Q(project_id=validated_params['project_id'])
        if 'employee_id' in validated_params:
            filters &= Q(employee_id=validated_params['employee_id'])
        if 'month' in validated_params:
            filters &= Q(date__month=validated_params['month'])
        if 'year' in validated_params:
            filters &= Q(date__year=validated_params['year'])
        
        if filters:
            queryset = queryset.filter(filters)
        
        return queryset.order_by('date', 'employee_id')
    
    def get_queryset(self):
        return Timesheet.objects.select_related('project', 'employee').all()



_HOLIDAYS: set[tuple[int, int]] = {
    (1,  1),   # New Year
    (3, 20),   # Independence Day
    (5,  1),   # Labour Day
    (7, 25),   # Republic Day
    (12, 17),  # Revolution Day
}


def calculate_working_days(start: date, end: date) -> int:
    count, current = 0, start
    while current <= end:
        if current.weekday() < 5 and (current.month, current.day) not in _HOLIDAYS:
            count += 1
        current += timedelta(days=1)
    return count


def month_working_days(year: int, month: int) -> int:
    last = _calendar.monthrange(year, month)[1]
    return calculate_working_days(date(year, month, 1), date(year, month, last))


def normal_hours(year: int, month: int) -> float:
    return month_working_days(year, month) * 8.0


def utilization_pct(billable: float, normal: float) -> float:
    if not normal:
        return 0.0
    return round(billable / normal * 100, 2)


def week_buckets(year: int, month: int) -> list[dict]:
    last = _calendar.monthrange(year, month)[1]
    buckets, week_dates, week_num = [], [], 1

    for d in range(1, last + 1):
        dt = date(year, month, d)
        week_dates.append(str(dt))
        if dt.weekday() == 6 or d == last:
            has_weekday = any(
                date.fromisoformat(s).weekday() < 5 for s in week_dates
            )
            if has_weekday:
                buckets.append({"label": f"Week {week_num}", "dates": week_dates[:]})
            week_num += 1
            week_dates = []

    return buckets


def _check_role(request) -> Response | None:
    role = getattr(getattr(request.user, "role", None), "name", "")
    if role not in _ALLOCATION_ROLES:
        return Response(
            {"detail": "You do not have permission to view allocation data."},
            status=403,
        )
    return None


def _photo_url(request, employee) -> str | None:
    if not employee.profile_photo:
        return None
    return request.build_absolute_uri(settings.MEDIA_URL + str(employee.profile_photo))


# ─── TAB 1 — Global Overview ───────────────────────────────────────────────────

class AllocationOverviewAPI(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        denied = _check_role(request)
        if denied:
            return denied

        month_str  = request.GET.get("month")
        year_str   = request.GET.get("year")
        project_id = request.GET.get("project_id")

        year  = int(year_str)  if year_str  else date.today().year
        month = int(month_str) if month_str else date.today().month

        capacity    = normal_hours(year, month)
        month_start = date(year, month, 1)
        month_end   = date(year, month, _calendar.monthrange(year, month)[1])
        qs = Timesheet.objects.select_related("project", "employee")
        qs = qs.filter(date__year=year, date__month=month)
        if project_id:
            qs = qs.filter(project_id=int(project_id))

        emp_ts: dict[int, list] = defaultdict(list)
        for ts in qs:
            emp_ts[ts.employee_id].append(ts)

        rows           = []
        project_set    = set()
        total_billable = 0.0
        util_list      = []

        for emp_id, ts_list in emp_ts.items():
            emp     = ts_list[0].employee
            bill    = sum(float(t.billablehours)    for t in ts_list)
            nonbill = sum(float(t.notbillablehours) for t in ts_list)

            if bill == 0 and nonbill == 0:
                continue

            util           = utilization_pct(bill, capacity)
            total_billable += bill
            util_list.append(util)

            proj_hours: dict[int, dict] = {}
            for ts in ts_list:
                if not ts.project:
                    continue
                pid = ts.project.id
                project_set.add(pid)
                if pid not in proj_hours:
                    proj_hours[pid] = {
                        "id":           pid,
                        "name":         ts.project.name,
                        "abbreviation": ts.project.abbreviation,
                        "billable":     0.0,
                    }
                proj_hours[pid]["billable"] += float(ts.billablehours)

            projects = [
                {
                    "id":            p["id"],
                    "name":          p["name"],
                    "abbreviation":  p["abbreviation"],
                    "allocationPct": utilization_pct(p["billable"], capacity),
                }
                for p in proj_hours.values()
            ]

            rows.append({
                "employeeId":       emp.id,
                "firstname":        emp.firstname,
                "lastname":         emp.lastname,
                "profile_photo":    _photo_url(request, emp),
                "normalHours":      capacity,
                "billableHours":    round(bill,    2),
                "nonBillableHours": round(nonbill, 2),
                "utilization":      util,
                "projects":         projects,
            })

        active_projects = Project.objects.filter(
            starter_at__lte=month_end,   # project started before/on last day of month
            end_date__gte=month_start,   # project ends on/after first day of month
        ).prefetch_related('assigned_to')

        if project_id:
            active_projects = active_projects.filter(id=int(project_id))

        emp_active_projects: dict[int, list] = defaultdict(list)
        for proj in active_projects:
            project_set.add(proj.id)
            for emp in proj.assigned_to.all():
                emp_active_projects[emp.id].append(proj)

        for emp_id, proj_list in emp_active_projects.items():
            if emp_id in emp_ts:
                continue  

            try:
                emp = User.objects.get(id=emp_id)
            except User.DoesNotExist:
                continue

            rows.append({
                "employeeId":       emp.id,
                "firstname":        emp.firstname,
                "lastname":         emp.lastname,
                "profile_photo":    _photo_url(request, emp),
                "normalHours":      capacity,
                "billableHours":    0.0,
                "nonBillableHours": 0.0,
                "utilization":      0.0,
                "projects": [
                    {
                        "id":            p.id,
                        "name":          p.name,
                        "abbreviation":  p.abbreviation,
                        "allocationPct": 0.0,
                    }
                    for p in proj_list
                ],
            })

        avg_util = round(sum(util_list) / len(util_list), 2) if util_list else 0.0

        return Response({
            "summary": {
                "totalEmployees": len(rows),
                "avgUtilization": avg_util,
                "totalBillable":  round(total_billable, 2),
                "activeProjects": len(project_set),
                "normalHours":    capacity,
            },
            "rows": rows,
        })


# ─── TAB 2 — By Project ────────────────────────────────────────────────────────

class ProjectAllocationAPI(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        denied = _check_role(request)
        if denied:
            return denied

        month_str = request.GET.get("month")
        year_str  = request.GET.get("year")

        year  = int(year_str)  if year_str  else date.today().year
        month = int(month_str) if month_str else date.today().month

        try:
            project = Project.objects.get(id=project_id)
        except Project.DoesNotExist:
            return Response({"error": "Project not found."}, status=404)

        capacity = normal_hours(year, month)
        buckets  = week_buckets(year, month)

        qs = (
            Timesheet.objects
            .select_related("project", "employee")
            .filter(project_id=project_id, date__year=year, date__month=month)
            .order_by("date", "employee_id")
        )

        positions: dict[int, str] = {
            pm.employee_id: pm.position or ""
            for pm in ProjectMember.objects.filter(project_id=project_id)
                                           .only("employee_id", "position")
        }

        emp_ts: dict[int, list] = defaultdict(list)
        for ts in qs:
            emp_ts[ts.employee_id].append(ts)

        rows        = []
        tot_bill    = 0.0
        tot_nonbill = 0.0
        tot_alloc   = 0.0
        tot_weekly  = [0.0] * len(buckets)

        for emp_id, ts_list in emp_ts.items():
            emp     = ts_list[0].employee
            bill    = sum(float(t.billablehours)    for t in ts_list)
            nonbill = sum(float(t.notbillablehours) for t in ts_list)
            alloc   = utilization_pct(bill, capacity)

            weekly = []
            for bucket in buckets:
                bucket_hours = sum(
                    float(t.billablehours) + float(t.notbillablehours)
                    for t in ts_list
                    if str(t.date) in bucket["dates"]
                )
                weekly.append(round(bucket_hours, 2))

            tot_bill    += bill
            tot_nonbill += nonbill
            tot_alloc   += alloc
            for i, h in enumerate(weekly):
                tot_weekly[i] += h

            pos = positions.get(emp_id) or getattr(emp, "position", "") or ""

            rows.append({
                "employeeId":    emp.id,
                "firstname":     emp.firstname,
                "lastname":      emp.lastname,
                "position":      pos,
                "profile_photo": _photo_url(request, emp),
                "allocationPct": alloc,
                "totalHours":    round(bill + nonbill, 2),
                "billable":      round(bill,            2),
                "nonBillable":   round(nonbill,         2),
                "weeklyHours":   weekly,
            })

        return Response({
            "projectName": project.name,
            "projectAbbr": project.abbreviation,
            "memberCount": len(rows),
            "normalHours": capacity,
            "weekLabels":  [b["label"] for b in buckets],
            "totals": {
                "allocationPct": round(tot_alloc,              2),
                "totalHours":    round(tot_bill + tot_nonbill, 2),
                "billable":      round(tot_bill,               2),
                "nonBillable":   round(tot_nonbill,            2),
                "weeklyHours":   [round(h, 2) for h in tot_weekly],
            },
            "rows": rows,
        })


# ─── TAB 3 — Employee Calendar ─────────────────────────────────────────────────

class EmployeeCalendarAPI(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, employee_id):
        denied = _check_role(request)
        if denied:
            return denied

        month_str  = request.GET.get("month")
        year_str   = request.GET.get("year")
        project_id = request.GET.get("project_id")

        year  = int(year_str)  if year_str  else date.today().year
        month = int(month_str) if month_str else date.today().month

        try:
            emp = User.objects.get(id=employee_id)
        except User.DoesNotExist:
            return Response({"error": "Employee not found."}, status=404)

        last_day = _calendar.monthrange(year, month)[1]
        capacity = normal_hours(year, month)
        wd_count = month_working_days(year, month)

        qs = (
            Timesheet.objects
            .select_related("project")
            .filter(employee_id=employee_id, date__year=year, date__month=month)
        )
        if project_id:
            qs = qs.filter(project_id=int(project_id))

        day_map: dict[int, list]       = defaultdict(list)
        seen_projects: dict[int, dict] = {}
        total_bill    = 0.0
        total_nonbill = 0.0

        for ts in qs:
            d    = ts.date.day
            bill = float(ts.billablehours)
            nb   = float(ts.notbillablehours)
            total_bill    += bill
            total_nonbill += nb

            if ts.project:
                seen_projects.setdefault(ts.project.id, {
                    "id":           ts.project.id,
                    "name":         ts.project.name,
                    "abbreviation": ts.project.abbreviation,
                })
                day_map[d].append({
                    "projectAbbr": ts.project.abbreviation,
                    "billable":    round(bill, 2),
                    "nonBillable": round(nb,   2),
                })

        calendar_days = []
        for d in range(1, last_day + 1):
            dt         = date(year, month, d)
            is_weekend = dt.weekday() >= 5 or (dt.month, dt.day) in _HOLIDAYS
            calendar_days.append({
                "day":       d,
                "isWeekend": is_weekend,
                "entries":   day_map.get(d, []),
            })

        month_name = _calendar.month_name[month]

        return Response({
            "employeeName":  f"{emp.firstname} {emp.lastname}",
            "monthLabel":    f"{month_name} {year}",
            "normalHours":   capacity,
            "workingDays":   wd_count,
            "totalBillable": round(total_bill,    2),
            "nonBillable":   round(total_nonbill, 2),
            "utilization":   utilization_pct(total_bill, capacity),
            "projects":      list(seen_projects.values()),
            "calendarDays":  calendar_days,
        })


# ─── TAB 4 — Heatmap ──────────────────────────────────────────────────────────

class AllocationHeatmapAPI(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        denied = _check_role(request)
        if denied:
            return denied

        month_str  = request.GET.get("month")
        year_str   = request.GET.get("year")
        project_id = request.GET.get("project_id")
        metric     = request.GET.get("metric", "utilization_pct")

        year  = int(year_str)  if year_str  else date.today().year
        month = int(month_str) if month_str else date.today().month

        last_day   = _calendar.monthrange(year, month)[1]
        all_days   = list(range(1, last_day + 1))
        is_weekend = []
        for d in all_days:
            dt = date(year, month, d)
            is_weekend.append(dt.weekday() >= 5 or (dt.month, dt.day) in _HOLIDAYS)

        qs = Timesheet.objects.select_related("employee").filter(
            date__year=year, date__month=month
        )
        if project_id:
            qs = qs.filter(project_id=int(project_id))

        emp_ts: dict[int, list] = defaultdict(list)
        for ts in qs:
            emp_ts[ts.employee_id].append(ts)

        rows = []
        for emp_id, ts_list in emp_ts.items():
            emp = ts_list[0].employee

            day_bill: dict[int, float]    = defaultdict(float)
            day_nonbill: dict[int, float] = defaultdict(float)
            for ts in ts_list:
                day_bill[ts.date.day]    += float(ts.billablehours)
                day_nonbill[ts.date.day] += float(ts.notbillablehours)

            values = []
            for d, weekend in zip(all_days, is_weekend):
                if weekend:
                    values.append(None)
                    continue
                bill = day_bill.get(d, 0.0)
                if metric == "billable_hours":
                    values.append(round(bill, 2))
                else:
                    values.append(round((bill / 8) * 100, 2))

            rows.append({
                "employeeId": emp.id,
                "firstname":  emp.firstname,
                "lastname":   emp.lastname,
                "values":     values,
            })

        return Response({
            "days":     all_days,
            "weekends": is_weekend,
            "rows":     rows,
        })









        
# class CSVAPI(APIView):
#     permission_classes=[IsAuthenticated]
#     def get(self, request, format=None):
#         try:
#             timesheets = Timesheet.objects.all()
#             csv_data = self.serialize_to_csv(timesheets)

#             # Create an HTTP response with CSV content
#             response = HttpResponse(content_type='text/csv')
#             response['Content-Disposition'] = 'attachment; filename="timesheets.xlsx"'

#             # Write the CSV data to the response
#             writer = csv.writer(response)
#             writer.writerows(csv_data)

#             return response
#         except Timesheet.DoesNotExist:
#             return Response({'error': 'No timesheets found'}, status=status.HTTP_404_NOT_FOUND)

#     def serialize_to_csv(self, timesheets):
#         csv_data = [['Date', 'Site', 'Location', 'Hours', 'Billable', 'Task', 'Status']]

#         for timesheet in timesheets:
#             serializer = TimesheetSerializer(instance=timesheet)
#             tasks = timesheet.tasks.all().values_list('task', 'status')

#             # Add timesheet data
#             csv_data.append([serializer.data['date'], serializer.data['site'], serializer.data['location'],
#                              serializer.data['hours'], serializer.data['billable'], '', ''])

#             # Add tasks data
#             for task in tasks:
#                 csv_data.append(['', '', '', '', '', task[0], task[1]])

#         return csv_data
    
# class ExcelAPI(APIView):
#     permission_classes=[IsAuthenticated]
#     def get(self, request, year=None , month=None, employee_id=None , format=None):
#         try:
#             timesheets = Timesheet.objects.all()

#             if employee_id:
#                 timesheets = timesheets.filter(employee_id=employee_id)
#             if month:
#                 month = int(month)
#                 if month < 1 or month > 12:
#                     return Response({'error': 'Invalid month'}, status=status.HTTP_400_BAD_REQUEST)
#                 timesheets = timesheets.filter(date__month=month)

#             if year:
#                 timesheets = timesheets.filter(date__year=year)

#             timesheets = timesheets.order_by('date')
#             workbook = self.serialize_to_excel(timesheets)

#             response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
#             response['Content-Disposition'] = 'attachment; filename="timesheets.xlsx"'

#             workbook.save(response)

#             return response
#         except Timesheet.DoesNotExist:
#             return Response({'error': 'No timesheets found'}, status=status.HTTP_404_NOT_FOUND)

#     def serialize_to_excel(self, timesheets):
#         workbook = Workbook()
#         worksheet = workbook.active
#         worksheet.append(['Employee Name', 'Employee Last Name', 'Employee Email', 'Date', 'Site', 'Location', 'Billable Hours', 'Not Billable Hours', 'Task', 'Status', 'Billable'])

#         total_billable_hours = 0
#         total_not_billable_hours = 0

#         for timesheet in timesheets:
#             serializer = TimesheetSerializer(instance=timesheet)
#             tasks = timesheet.tasks.all().values_list('task', 'status' , 'billable')

#             employee_name = timesheet.employee.firstname
#             employee_last_name = timesheet.employee.lastname
#             employee_email = timesheet.employee.email

#             billable_hours = serializer.data['billablehours']
#             not_billable_hours = serializer.data['notbillablehours']

#             total_billable_hours += billable_hours
#             total_not_billable_hours += not_billable_hours

#             worksheet.append([
#                 employee_name,
#                 employee_last_name,
#                 employee_email,
#                 serializer.data['date'], 
#                 serializer.data['site'], 
#                 serializer.data['location'],
#                 billable_hours, 
#                 not_billable_hours, 
#                 '', 
#                 '',
#                 ''
#             ])

#             for task in tasks:
#                 worksheet.append(['', '', '', '', '', '', '', '', task[0], task[1] , task[2]])

#         # Add total billable hours and total not billable hours
#         last_row_index = len(timesheets) + 1
#         worksheet.append(['', '', '', '', '', '', '', '', '', '', ''])
#         worksheet.append(['', '', '', '', '', '', '', 'Total Billable Hours:', total_billable_hours,  '', ''])
#         worksheet.append(['', '', '', '', '', '', '' ,'Total Not Billable Hours:', total_not_billable_hours, '', ''])

#         # Apply bold font to the total rows
#         # for row in worksheet.iter_rows(min_row=last_row_index + 1, max_row=last_row_index + 3):
#         #     for cell in row:
#         #         cell.font = Font(bold=True)
#         # Adjust column widths to fit content
#         # for col in worksheet.columns:
#         #     max_length = 0
#         #     column = col[0].column_letter
#         #     for cell in col:
#         #         try:
#         #             if len(str(cell.value)) > max_length:
#         #                 max_length = len(cell.value)
#         #         except:
#         #             pass
#         #     adjusted_width = (max_length + 2) * 1.2
#         #     worksheet.column_dimensions[column].width = adjusted_width
#         return workbook
#     def post(self, request, format=None):
#         if 'file' not in request.FILES:
#             return Response({'error': 'No file uploaded'}, status=status.HTTP_400_BAD_REQUEST)

#         file = request.FILES['file']

#         if file.name.endswith('.xlsx'):
#             return self.import_from_excel(file)
#         elif file.name.endswith('.csv'):
#             return self.import_from_csv(file)
#         else:
#             return Response({'error': 'Invalid file format'}, status=status.HTTP_400_BAD_REQUEST)

#     def import_from_excel(self, file):
#         try:
#             workbook = openpyxl.load_workbook(file)
#             sheet = workbook.active
            
#             timesheet_data = {}  # Dictionary to store timesheet data
            
#             for row_index, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
#                 # Check if the row contains timesheet data
#                 if all(cell is not None for cell in row[:7]):
#                     # Unpack values from row, handle empty cells appropriately
#                     employee_id, project_id, date, site, location, billablehours,notbillablehours = row[:7]
#                     if isinstance(date, datetime):  # Check if date is already datetime object
#                         pass  # No need to convert
#                     elif isinstance(date, str):  # Check if date is string
#                         date = datetime.strptime(date, '%d/%m/%Y')
#                     else:
#                         raise ValueError("Invalid date format")

#                     # Add timesheet data to dictionary
#                     timesheet_data[(employee_id, project_id, date, site, location, billablehours,notbillablehours)] = []
                
#                 # Check if the row contains task data
#                 elif any(cell is not None for cell in row[7:]):
#                     if not timesheet_data:
#                         raise ValueError("Task found without preceding timesheet data")
                    
#                     # Extract task, status, and billable data
#                     task, Status, billable = row[7:10]  # Correct indexing
#                     print(f"Row {row_index}: Task: {task}, Status: {Status}, Billable: {billable}")
                    
#                     # Append task, status, and billable to the last added timesheet entry
#                     timesheet_data[list(timesheet_data.keys())[-1]].append((task, Status, billable))
            
#             # Create Timesheet and Task objects
#             for timesheet_info, tasks_info in timesheet_data.items():
#                 print(timesheet_info)
#                 print(tasks_info)
#                 timesheet = Timesheet.objects.create(
#                     employee_id=timesheet_info[0] if timesheet_info[0] else None,
#                     project_id=timesheet_info[1] if timesheet_info[1] else None,
#                     date=timesheet_info[2],
#                     site=timesheet_info[3],
#                     location=timesheet_info[4],
#                     billablehours=timesheet_info[5],
#                     notbillablehours=timesheet_info[6]
#                 )
#                 # for task_info in tasks_info:
#                 #     Task.objects.create(
#                 #         timesheet=timesheet,
#                 #         task=task_info[0],
#                 #         status=task_info[1],
#                 #         billable=task_info[2] if task_info[2] is not None else None  # Use 'billable' instead of 'Billable'
#                 #     )
            
#             print("Data imported successfully")
#             return Response({'message': 'Data imported successfully'}, status=status.HTTP_201_CREATED)
        
#         except Exception as e:
#             print(f"Error importing data at row {row_index}: {str(e)}")
#             return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)




#     def import_from_csv(self, file):
        # try:
        #     decoded_file = file.read().decode('utf-8-sig')
        #     csv_reader = csv.DictReader(TextIOWrapper(decoded_file, 'utf-8-sig'))

        #     timesheet_data = {}
        #     current_timesheet = None

        #     for row in csv_reader:
        #         # Check if the row contains timesheet data
        #         if all(row.values()):
        #             # Extract timesheet data
        #             employee_id = row['Employee ID']
        #             project_id = row['Project ID']
        #             date = row['Date'],
        #             site = row['Site']
        #             location = row['Location']
        #             hours = row['Hours']
        #             billable = row['Billable']
                    
        #             # Create a new Timesheet object
        #             current_timesheet = Timesheet.objects.create(
        #                 employee_id=employee_id,
        #                 project_id=project_id,
        #                 date=date,
        #                 site=site,
        #                 location=location,
        #                 hours=hours,
        #                 billable=billable
        #             )
                    
        #             # Initialize an empty list for tasks associated with this timesheet
        #             timesheet_data[current_timesheet] = []
        #         else:
        #             # If the row contains task data, append it to the list of tasks for the current timesheet
        #             timesheet_data[current_timesheet].append((row['Task'], row['Status']))

        #     # Create Task objects associated with the corresponding Timesheet
        #     # for timesheet, tasks_info in timesheet_data.items():
        #     #     for task_info in tasks_info:
        #     #         Task.objects.create(
        #     #             timesheet=timesheet,
        #     #             task=task_info[0],
        #     #             status=task_info[1]
        #     #         )

        #     return Response({'message': 'Data imported successfully'}, status=status.HTTP_201_CREATED)

        # except Exception as e:
        #     return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)