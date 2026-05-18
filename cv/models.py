from django.db import models

from authentication.models import User

# Create your models here.
# --- Enhancements ---
ELEMENTARY_PROFICIENCY = 'Elementary Proficiency'
LIMITED_WORKING_PROFICIENCY = 'Limited Working Proficiency'
PROFESSIONAL_WORKING_PROFICIENCEY = 'Professional Working Proficiency'
FULL_PROFESSIONAL_PROFICIENCEY = 'Full Professional Proficiency'
NATIVE_OR_BILINGUAL_PROFICIENCEY = 'Native or Bilingual Proficiency'
LANGUAGE_LEVEL_CHOICES = [
        (ELEMENTARY_PROFICIENCY, 'Elementary Proficiency'),
        (LIMITED_WORKING_PROFICIENCY, 'Limited Working Proficiency'),
        (PROFESSIONAL_WORKING_PROFICIENCEY, 'Professional Working Proficiency'),
        (FULL_PROFESSIONAL_PROFICIENCEY, 'Full Professional Proficiency'),
        (NATIVE_OR_BILINGUAL_PROFICIENCEY, 'Native or Bilingual Proficiency'),
    ]

class CV(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='cv')
    summary = models.TextField()

class Experience(models.Model):
    cv = models.ForeignKey(CV, on_delete=models.CASCADE, related_name='experiences')
    company = models.CharField(max_length=200)
    country = models.CharField(max_length=200)
    customer = models.CharField(max_length=200)
    project = models.CharField(max_length=200)
    position = models.CharField(max_length=200)
    industry = models.CharField(max_length=200)
    description = models.TextField()
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)  # null = Present

class Education(models.Model):
    cv = models.ForeignKey(CV, on_delete=models.CASCADE, related_name='educations')
    degree = models.CharField(max_length=200)
    field_of_study = models.CharField(max_length=200)
    institution = models.CharField(max_length=200)
    start_date = models.DateField()
    end_date = models.DateField()

class Certification(models.Model):
    cv = models.ForeignKey(CV, on_delete=models.CASCADE, related_name='certifications')
    name = models.CharField(max_length=200)
    issued_by = models.CharField(max_length=200)
    issue_date = models.DateField()

class Training(models.Model):
    cv = models.ForeignKey(CV, on_delete=models.CASCADE, related_name='trainings')
    training_name = models.CharField(max_length=200)
    provider = models.CharField(max_length=200)
    start_date = models.DateField()
    end_date = models.DateField()

class DigitalCompetencie(models.Model):
    cv = models.ForeignKey(CV, on_delete=models.CASCADE, related_name='digital_competencies')
    competencie = models.CharField(max_length=200)

class Language(models.Model):
    cv = models.ForeignKey(CV, on_delete=models.CASCADE, related_name='languages')
    language = models.CharField(max_length=200)
    language_level = models.CharField(max_length=200,choices=LANGUAGE_LEVEL_CHOICES ,default="Elementary Proficiency")

class Skill(models.Model):
    cv = models.ForeignKey(CV, on_delete=models.CASCADE, related_name='skills')
    skill = models.CharField(max_length=200)
