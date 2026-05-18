from rest_framework import serializers

from cv.models import CV

from .models import Experience

from .models import Education

from .models import Certification

from .models import Training

from .models import DigitalCompetencie

from .models import Language

from .models import Skill





class CVSerializer(serializers.ModelSerializer):
    class Meta:
        model = CV
        fields = ['summary']
 


class ExperienceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Experience
        fields = '__all__'
        extra_kwargs = {
            'cv': {'required': False} 
        }

class EducationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Education
        fields = '__all__'
        extra_kwargs = {
            'cv': {'required': False} 
        }

class CertificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Certification
        fields = '__all__'
        extra_kwargs = {
            'cv': {'required': False} 
        }


class TrainingSerializer(serializers.ModelSerializer):
    class Meta:
        model = Training
        fields = '__all__'
        extra_kwargs = {
            'cv': {'required': False} 
        }



class DigitalCompetencieSerializer(serializers.ModelSerializer):
    class Meta:
        model = DigitalCompetencie
        fields = '__all__'
        extra_kwargs = {
            'cv': {'required': False} 
        }


class LanguageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Language
        fields = '__all__'
        extra_kwargs = {
            'cv': {'required': False} 
        }


class SkillSerializer(serializers.ModelSerializer):
    class Meta:
        model = Skill
        fields = '__all__'
        extra_kwargs = {
            'cv': {'required': False} 
        }
