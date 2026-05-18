from django.db import models
from django.core.exceptions import ValidationError


# ── Shared choices ────────────────────────────────────────────────────────────

class NeededLevel(models.TextChoices):
    APPRENTICE   = 'Apprentice',   'Apprentice'
    PRACTITIONER = 'Practitioner', 'Practitioner'
    ADVANCED     = 'Advanced',     'Advanced'
    EXPERT       = 'Expert',       'Expert'


# ── Master Skill Library ──────────────────────────────────────────────────────

class Skill(models.Model):

    skill_family      = models.CharField(max_length=45)
    skill_name        = models.CharField(max_length=45, unique=True)
    description       = models.CharField(max_length=55, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering   = ['skill_family', 'skill_name']
        verbose_name        = 'Skill'
        verbose_name_plural = 'Skills'

    def __str__(self):
        return f'{self.skill_family} / {self.skill_name}'

    def clean(self):
        self.skill_name   = self.skill_name.strip()
        self.skill_family = self.skill_family.strip()

    @property
    def used_in_matrices(self):
        return SkillMatrix.objects.filter(skill_entries__skill=self).distinct()


# ── Job Family ────────────────────────────────────────────────────────────────

class JobFamily(models.Model):

    name        = models.CharField(max_length=100)
    department  = models.CharField(max_length=100, blank=True, default='')
    description = models.CharField(max_length=260, blank=True, default='')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together     = [('name', 'department')]
        ordering            = ['name']
        verbose_name        = 'Job Family'
        verbose_name_plural = 'Job Families'

    def __str__(self):
        return f'{self.name} ({self.department})' if self.department else self.name

    def clean(self):
        self.name       = self.name.strip()
        self.department = self.department.strip()

    @property
    def status(self):
        """Active once linked to at least one Skill Matrix."""
        return 'Active' if self.matrices.exists() else 'Draft'

    @property
    def used_in_matrices_count(self):
        return self.matrices.count()


class JobLevel(models.Model):

    job_family       = models.ForeignKey(
        JobFamily,
        related_name='levels',
        on_delete=models.CASCADE,
    )
    title            = models.CharField(max_length=100)
    experience_years = models.PositiveIntegerField(default=0)
    order            = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together     = [('job_family', 'title')]
        ordering            = ['order', 'experience_years']
        verbose_name        = 'Job Level'
        verbose_name_plural = 'Job Levels'

    def __str__(self):
        return f'{self.job_family.name} › {self.title}'

    def clean(self):
        self.title = self.title.strip()


# ── Skill Matrix ──────────────────────────────────────────────────────────────

class SkillMatrix(models.Model):

    job_family        = models.ForeignKey(
        JobFamily,
        related_name='matrices',
        on_delete=models.PROTECT,   # cannot delete a JF that has matrices
    )
    job_level         = models.ForeignKey(
        JobLevel,
        related_name='matrices',
        on_delete=models.PROTECT,   # cannot delete a level that has a matrix
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together     = [('job_family', 'job_level')]
        ordering            = ['job_family__name', 'job_level__order']
        verbose_name        = 'Skill Matrix'
        verbose_name_plural = 'Skill Matrices'

    def __str__(self):
        return f'{self.job_family.name} › {self.job_level.title}'

    def clean(self):
        # Ensure job_level belongs to the selected job_family
        if self.job_level_id and self.job_family_id:
            if self.job_level.job_family_id != self.job_family_id:
                raise ValidationError(
                    {'job_level': 'The selected career level does not belong to the chosen job family.'}
                )

    @property
    def status(self):
        return 'Draft'

    @property
    def level_title(self):
        return self.job_level.title


class SkillMatrixEntry(models.Model):
    matrix      = models.ForeignKey(
        SkillMatrix,
        related_name='skill_entries',
        on_delete=models.CASCADE,  
    )
    skill       = models.ForeignKey(
        Skill,
        related_name='matrix_entries',
        on_delete=models.PROTECT,   
    )
    needed_level = models.CharField(
        max_length=20,
        choices=NeededLevel.choices,
    )

    class Meta:
        unique_together     = [('matrix', 'skill')]
        ordering            = ['skill__skill_family', 'skill__skill_name']
        verbose_name        = 'Skill Matrix Entry'
        verbose_name_plural = 'Skill Matrix Entries'

    def __str__(self):
        return f'{self.matrix} | {self.skill.skill_name} ({self.needed_level})'