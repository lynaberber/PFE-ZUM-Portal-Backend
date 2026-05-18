from rest_framework import serializers
from django.db import transaction

from .models import (
    Skill,
    JobFamily,
    JobLevel,
    SkillMatrix,
    SkillMatrixEntry,
    NeededLevel,
)


# ── Master Skill Library ──────────────────────────────────────────────────────

class SkillSerializer(serializers.ModelSerializer):

    used_in_matrices       = serializers.SerializerMethodField(read_only=True)
    used_in_matrices_count = serializers.SerializerMethodField(read_only=True)
    linked_matrices        = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
        required=False,
        default=list,
    )
    class Meta:
        model  = Skill
        fields = [
            'id',
            'skill_family',
            'skill_name',
            'description',
            'used_in_matrices',
            'used_in_matrices_count',
            'linked_matrices',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    # ── Computed fields ───────────────────────────────────────────────────────

    def get_used_in_matrices(self, obj):
        return list(
            obj.matrix_entries.values_list('matrix_id', flat=True).distinct()
        )

    def get_used_in_matrices_count(self, obj):
        return obj.matrix_entries.values('matrix_id').distinct().count()

    # ── Validation ────────────────────────────────────────────────────────────

    def validate_skill_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Skill name cannot be blank.')

        qs = Skill.objects.filter(skill_name__iexact=value)
        # On update, exclude the current instance
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(
                f'A skill named "{value}" already exists. Skill names must be unique.'
            )
        return value

    def validate_skill_family(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Skill family cannot be blank.')
        return value
    def validate_linked_matrices(self, value):
        existing = set(
            SkillMatrix.objects.filter(pk__in=value).values_list('pk', flat=True)
        )
        missing = set(value) - existing
        if missing:
            raise serializers.ValidationError(
                f'Matrix IDs do not exist: {sorted(missing)}'
            )
        return value

    @transaction.atomic
    def create(self, validated_data):
        linked_matrices = validated_data.pop('linked_matrices', [])
        skill = Skill.objects.create(**validated_data)
        self._sync_matrix_entries(skill, linked_matrices)
        return skill
    @transaction.atomic
    def update(self, instance, validated_data):
        linked_matrices = validated_data.pop('linked_matrices', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        if linked_matrices is not None:
            self._sync_matrix_entries(instance, linked_matrices)
        return instance
    @staticmethod
    def _sync_matrix_entries(skill, matrix_ids):
        desired  = set(matrix_ids)
        current  = set(
            skill.matrix_entries.values_list('matrix_id', flat=True)
        )

        skill.matrix_entries.filter(matrix_id__in=(current - desired)).delete()

        SkillMatrixEntry.objects.bulk_create([
            SkillMatrixEntry(
                matrix_id=matrix_id,
                skill=skill,
                needed_level=NeededLevel.APPRENTICE,
            )
            for matrix_id in (desired - current)
        ], ignore_conflicts=True)


# ── Job Family ────────────────────────────────────────────────────────────────

class JobLevelSerializer(serializers.ModelSerializer):
    class Meta:
        model  = JobLevel
        fields = ['id', 'title', 'experience_years', 'order']
        read_only_fields = ['id']

    def validate_title(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Level title cannot be blank.')
        return value


class JobFamilyListSerializer(serializers.ModelSerializer):

    levels               = JobLevelSerializer(many=True, read_only=True)
    status               = serializers.ReadOnlyField()
    used_in_matrices     = serializers.ReadOnlyField(source='used_in_matrices_count')

    class Meta:
        model  = JobFamily
        fields = [
            'id', 'name', 'department', 'description',
            'levels', 'status', 'used_in_matrices',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'status', 'used_in_matrices', 'created_at', 'updated_at']


class JobFamilyWriteSerializer(serializers.ModelSerializer):
    levels = JobLevelSerializer(many=True, required=False, default=list)

    class Meta:
        model  = JobFamily
        fields = ['id', 'name', 'department', 'description', 'levels']
        read_only_fields = ['id']

    # ── Field-level validation ────────────────────────────────────────────────

    def validate_name(self, value):
        return value.strip()

    def validate_department(self, value):
        return value.strip() if value else ''

    # ── Object-level validation ───────────────────────────────────────────────

    def validate(self, attrs):
        name       = attrs.get('name', getattr(self.instance, 'name', '')).strip()
        department = attrs.get('department', getattr(self.instance, 'department', '')).strip()

        # Unique (name, department) check
        qs = JobFamily.objects.filter(name__iexact=name, department__iexact=department)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(
                {
                    'name': (
                        f'A job family named "{name}" already exists '
                        f'in department "{department or "(none)"}". '
                        'Job family names must be unique per department.'
                    )
                }
            )

        # Level title uniqueness within the submitted payload
        levels = attrs.get('levels', [])
        titles = [lv['title'].strip().lower() for lv in levels]
        if len(titles) != len(set(titles)):
            raise serializers.ValidationError(
                {'levels': 'Level titles must be unique within a job family.'}
            )

        return attrs

    # ── Create / Update with nested levels ───────────────────────────────────

    @transaction.atomic
    def create(self, validated_data):
        levels_data = validated_data.pop('levels', [])
        job_family  = JobFamily.objects.create(**validated_data)
        self._save_levels(job_family, levels_data)
        return job_family

    @transaction.atomic
    def update(self, instance, validated_data):
        levels_data = validated_data.pop('levels', None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        if levels_data is not None:
            instance.levels.all().delete()
            self._save_levels(instance, levels_data)

        return instance

    @staticmethod
    def _save_levels(job_family, levels_data):
        for idx, level in enumerate(levels_data):
            JobLevel.objects.create(
                job_family=job_family,
                title=level['title'].strip(),
                experience_years=level.get('experience_years', 0),
                order=level.get('order', idx),
            )


# ── Skill Matrix ──────────────────────────────────────────────────────────────

class SkillMatrixEntrySerializer(serializers.ModelSerializer):

    skill_family = serializers.CharField(source='skill.skill_family', read_only=True)
    skill_name   = serializers.CharField(source='skill.skill_name',   read_only=True)

    skill_id     = serializers.PrimaryKeyRelatedField(
        queryset=Skill.objects.all(),
        source='skill',
        write_only=True,
        required=False,
    )

    class Meta:
        model  = SkillMatrixEntry
        fields = [
            'id',
            'skill_id',      # write
            'skill_family',  # read
            'skill_name',    # read
            'needed_level',
        ]
        read_only_fields = ['id', 'skill_family', 'skill_name']

    def validate_needed_level(self, value):
        valid = {choice.value for choice in NeededLevel}
        if value not in valid:
            raise serializers.ValidationError(
                f'Invalid needed level "{value}". Allowed: {sorted(valid)}'
            )
        return value


class SkillMatrixReadSerializer(serializers.ModelSerializer):

    job_family_name = serializers.CharField(source='job_family.name',       read_only=True)
    level_title     = serializers.CharField(source='job_level.title',        read_only=True)
    department      = serializers.CharField(source='job_family.department',  read_only=True)
    status          = serializers.ReadOnlyField()
    skills          = SkillMatrixEntrySerializer(source='skill_entries', many=True, read_only=True)

    class Meta:
        model  = SkillMatrix
        fields = [
            'id',
            'job_family',
            'job_family_name',
            'job_level',
            'level_title',
            'department',
            'status',
            'skills',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields


class SkillMatrixWriteSerializer(serializers.ModelSerializer):

    skills = serializers.ListField(
        child=serializers.DictField(),
        required=False,
        default=list,
        write_only=True,
    )

    class Meta:
        model  = SkillMatrix
        fields = ['id', 'job_family', 'job_level', 'skills']
        read_only_fields = ['id']

    # ── Object-level validation ───────────────────────────────────────────────

    def validate(self, attrs):
        job_family = attrs.get('job_family', getattr(self.instance, 'job_family', None))
        job_level  = attrs.get('job_level',  getattr(self.instance, 'job_level',  None))

        if job_family and job_level:
            if job_level.job_family_id != job_family.pk:
                raise serializers.ValidationError(
                    {'job_level': 'The selected career level does not belong to the chosen job family.'}
                )

            qs = SkillMatrix.objects.filter(job_family=job_family, job_level=job_level)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {
                        'job_level': (
                            f'A matrix for "{job_family.name} › {job_level.title}" '
                            'already exists.'
                        )
                    }
                )

        skills_data = attrs.get('skills', [])
        self._validate_skill_entries(skills_data)

        return attrs

    @staticmethod
    def _validate_skill_entries(skills_data):
        seen_skill_ids = set()
        valid_levels   = {choice.value for choice in NeededLevel}

        for idx, entry in enumerate(skills_data):
            skill_id     = entry.get('skill_id')
            needed_level = entry.get('needed_level')

            if skill_id is None:
                raise serializers.ValidationError(
                    {'skills': f'Entry {idx + 1}: skill_id is required.'}
                )
            if not Skill.objects.filter(pk=skill_id).exists():
                raise serializers.ValidationError(
                    {'skills': f'Entry {idx + 1}: skill with id={skill_id} does not exist.'}
                )
            if needed_level not in valid_levels:
                raise serializers.ValidationError(
                    {
                        'skills': (
                            f'Entry {idx + 1}: invalid needed_level "{needed_level}". '
                            f'Allowed: {sorted(valid_levels)}'
                        )
                    }
                )
            if skill_id in seen_skill_ids:
                raise serializers.ValidationError(
                    {'skills': f'Skill id={skill_id} appears more than once in this matrix.'}
                )
            seen_skill_ids.add(skill_id)

    # ── Create / Update ───────────────────────────────────────────────────────

    @transaction.atomic
    def create(self, validated_data):
        skills_data = validated_data.pop('skills', [])
        matrix      = SkillMatrix.objects.create(**validated_data)
        self._save_entries(matrix, skills_data)
        return matrix

    @transaction.atomic
    def update(self, instance, validated_data):
        skills_data = validated_data.pop('skills', None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        if skills_data is not None:
            instance.skill_entries.all().delete()
            self._save_entries(instance, skills_data)

        return instance

    @staticmethod
    def _save_entries(matrix, skills_data):
        entries = [
            SkillMatrixEntry(
                matrix=matrix,
                skill_id=entry['skill_id'],
                needed_level=entry['needed_level'],
            )
            for entry in skills_data
        ]
        SkillMatrixEntry.objects.bulk_create(entries)