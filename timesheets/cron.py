from django.utils import timezone
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from timesheet.settings import FRONTENDURL
from datetime import timedelta
from .models import Timesheet, Project


def get_unfilled_users(project, target_date):
    """Return users in project.assigned_to who did not submit timesheet for target_date"""
    filled_users = Timesheet.objects.filter(
        project=project, date=target_date
    ).values_list('employee_id', flat=True)
    
    return project.assigned_to.exclude(id__in=filled_users)


def send_timesheet_reminder_email(user, project, target_date,subject):
    """Send timesheet reminder email using template"""
    # Generate timesheet URL with project ID
    timesheet_url = f"{FRONTENDURL}/timesheet/employee/timesheet-list/{project.id}/"
    
    context = {
        'user': user,
        'project': project,
        'target_date': target_date,
        'first_name': user.firstname,
        'project_name': project.name,
        'timesheet_url': timesheet_url,
    }

    html_message = render_to_string(f'timesheets/timesheet-reminder.html', context)
    
    # Create HTML email
    email = EmailMultiAlternatives(
        subject=subject,
        body=html_message,
        to=[user.email]
    )
    email.content_subtype = "html"  # Set email content type to HTML
    
    try:
        email.send()
    except Exception as e:
        # Log the error if needed
        print(f"Failed to send email to {user.email}: {e}")


def remind_yesterday_timesheets():
    """Cron job → send reminder at 10 AM for yesterday's timesheets"""
    target_date = timezone.now().date() - timedelta(days=1)
    
    projects = Project.objects.filter(
        status=Project.ETAT_ACTIVE,
        end_date__gte=target_date
    )
    
    for project in projects:
        unfilled_users = get_unfilled_users(project, target_date)
        for user in unfilled_users:
            send_timesheet_reminder_email(
                user=user,
                project=project,
                target_date=target_date,
                subject=f"Overdue Timesheet-{project.name} Project"
            )


def remind_today_timesheets():
    """Cron job → send reminder at 16:30 PM for today's timesheets"""
    target_date = timezone.now().date()
    
    projects = Project.objects.filter(
        status=Project.ETAT_ACTIVE,
        end_date__gte=target_date
    )
    
    for project in projects:
        unfilled_users = get_unfilled_users(project, target_date)
        for user in unfilled_users:
            send_timesheet_reminder_email(
                user=user,
                project=project,
                target_date=target_date,
                subject=f"Due Timesheet-{project.name} Project"
            )