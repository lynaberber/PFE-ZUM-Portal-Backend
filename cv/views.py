from django.http import HttpResponse
from django.contrib.auth import get_user_model

User = get_user_model()

from django.shortcuts import render
from rest_framework.decorators import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated

from authentication.models import User
from cv.models import CV
from .serializers import CVSerializer
# Create your views here.

from django.shortcuts import get_object_or_404
import io
from django.template.loader import get_template
# from weasyprint import HTML
import os
from django.conf import settings
from html.parser import HTMLParser






from authentication.models import User

from cv.models import CV
from .serializers import CVSerializer


from cv.models import Experience
from .serializers import ExperienceSerializer

from .models import LANGUAGE_LEVEL_CHOICES, Education
from .serializers import EducationSerializer


#Education
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from .models import LANGUAGE_LEVEL_CHOICES, Education
from .serializers import EducationSerializer

from .models import Certification
from .serializers import CertificationSerializer


from .models import Training
from .serializers import TrainingSerializer


from .models import DigitalCompetencie
from .serializers import DigitalCompetencieSerializer


from .models import Language
from .serializers import LanguageSerializer

from .models import Skill
from .serializers import SkillSerializer




class CVAPI(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, format=None, *args, **kwargs):
        user_id = self.kwargs.get('userid')
        data = request.data

        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return Response({"error": "User not found."}, status=status.HTTP_404_NOT_FOUND)

        if CV.objects.filter(user=user).exists():
            return Response({"error": "CV already exists for this user."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = CVSerializer(data=data)
        if serializer.is_valid():
            serializer.save(user=user)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST) 

        
    def get(self, request, format=None, *args, **kwargs):

        user_id = self.kwargs.get('userid')

        if user_id:
            try:
                cv = CV.objects.get(user=user_id)
                customer_serializer = CVSerializer(cv, context={'request': request})
                return Response(customer_serializer.data, status=status.HTTP_200_OK)
            except CV.DoesNotExist:
                return Response({'error': 'CV not found'}, status=status.HTTP_404_NOT_FOUND)

    
    def delete(self, request, format=None, *args, **kwargs):
        user_id = self.kwargs.get('userid')

        if user_id:
            try:
                cv = CV.objects.get(user=user_id)
                cv.delete()
                return Response({'message': 'CV deleted successfully.'}, status=status.HTTP_204_NO_CONTENT)
            except CV.DoesNotExist:
                return Response({'error': 'CV not found'}, status=status.HTTP_404_NOT_FOUND)
            


    def put(self, request, format=None, *args, **kwargs):
        
        user_id = self.kwargs.get('userid')

        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return Response({"error": "User not found."}, status=status.HTTP_404_NOT_FOUND)


        try:
            cv = CV.objects.get(user=user_id)
        except CV.DoesNotExist:
            serializer = CVSerializer(data=request.data)
            if serializer.is_valid():
                serializer.save(user=user)
                return Response(serializer.data, status=status.HTTP_201_CREATED)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
            

        serializer = CVSerializer(cv, data=request.data, partial=True)  # use partial=True to allow partial updates
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    



class ExperienceAPI(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, format=None, *args, **kwargs):
        user_id = self.kwargs.get('userid')
        data = request.data

        try:
            cv = CV.objects.get(user__id=user_id)
        except CV.DoesNotExist:
            return Response({"error": "CV not found for this user."}, status=status.HTTP_404_NOT_FOUND)
        
        serializer = ExperienceSerializer(data=data)
        if serializer.is_valid():
            serializer.save(cv=cv)  # assuming Experience has a ForeignKey to User
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def get(self, request, format=None, *args, **kwargs):
        user_id = self.kwargs.get('userid')

        try:
            experiences = Experience.objects.filter(cv__user__id=user_id)
        except Experience.DoesNotExist:
            return Response({"error": "Experiences not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = ExperienceSerializer(experiences, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def put(self, request, format=None, *args, **kwargs):
        experience_id = self.kwargs.get('experienceid')

        try:
            experience = Experience.objects.get(pk=experience_id)
        except Experience.DoesNotExist:
            return Response({'error': 'Experience not found'}, status=status.HTTP_404_NOT_FOUND)

        serializer = ExperienceSerializer(experience, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, format=None, *args, **kwargs):
        experience_id = self.kwargs.get('experienceid')
        print("DELETE request for experience_id =", experience_id)

        try:
            experience = Experience.objects.get(pk=experience_id)
            experience.delete()
            return Response({'message': 'Experience deleted successfully.'}, status=status.HTTP_204_NO_CONTENT)
        except Experience.DoesNotExist:
            return Response({'error': 'Experience not found'}, status=status.HTTP_404_NOT_FOUND)

        

class EducationAPI(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, format=None, *args, **kwargs):
        user_id = self.kwargs.get('userid')
        data = request.data

        try:
            cv = CV.objects.get(user__id=user_id)
        except CV.DoesNotExist:
            return Response({"error": "CV not found for this user."}, status=status.HTTP_404_NOT_FOUND)
        
        serializer = EducationSerializer(data=data)
        if serializer.is_valid():
            serializer.save(cv=cv)  # assuming Education has a ForeignKey to User
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def get(self, request, format=None, *args, **kwargs):
        user_id = self.kwargs.get('userid')

        try:
            educations = Education.objects.filter(cv__user__id=user_id)
        except Education.DoesNotExist:
            return Response({"error": "Education not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = EducationSerializer(educations, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def put(self, request, format=None, *args, **kwargs):
        education_id = self.kwargs.get('educationid')

        try:
            education = Education.objects.get(pk=education_id)
        except Education.DoesNotExist:
            return Response({'error': 'Education not found'}, status=status.HTTP_404_NOT_FOUND)

        serializer = EducationSerializer(education, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, format=None, *args, **kwargs):
        education_id = self.kwargs.get('educationid')
        print("DELETE request for education_id =", education_id)

        try:
            education = Education.objects.get(pk=education_id)
            education.delete()
            return Response({'message': 'Education deleted successfully.'}, status=status.HTTP_204_NO_CONTENT)
        except Education.DoesNotExist:
            return Response({'error': 'Education not found'}, status=status.HTTP_404_NOT_FOUND)
        


class CertificationAPI(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, format=None, *args, **kwargs):
        user_id = self.kwargs.get('userid')
        data = request.data

        try:
            cv = CV.objects.get(user__id=user_id)
        except CV.DoesNotExist:
            return Response({"error": "CV not found for this user."}, status=status.HTTP_404_NOT_FOUND)
        
        serializer = CertificationSerializer(data=data)
        if serializer.is_valid():
            serializer.save(cv=cv)  # assuming Certification has a ForeignKey to User
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def get(self, request, format=None, *args, **kwargs):
        user_id = self.kwargs.get('userid')

        try:
            certifications = Certification.objects.filter(cv__user__id=user_id)
        except Certification.DoesNotExist:
            return Response({"error": "Certification not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = CertificationSerializer(certifications, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def put(self, request, format=None, *args, **kwargs):
        certification_id = self.kwargs.get('certificationid')

        try:
            certification = Certification.objects.get(pk=certification_id)
        except Certification.DoesNotExist:
            return Response({'error': 'Certification not found'}, status=status.HTTP_404_NOT_FOUND)

        serializer = CertificationSerializer(certification, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, format=None, *args, **kwargs):
        certification_id = self.kwargs.get('certificationid')
        print("DELETE request for certification_id =", certification_id)

        try:
            certification = Certification.objects.get(pk=certification_id)
            certification.delete()
            return Response({'message': 'Certification deleted successfully.'}, status=status.HTTP_204_NO_CONTENT)
        except Certification.DoesNotExist:
            return Response({'error': 'Certification not found'}, status=status.HTTP_404_NOT_FOUND)
        



class TrainingAPI(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, format=None, *args, **kwargs):
        user_id = self.kwargs.get('userid')
        data = request.data

        try:
            cv = CV.objects.get(user__id=user_id)
        except CV.DoesNotExist:
            return Response({"error": "CV not found for this user."}, status=status.HTTP_404_NOT_FOUND)
        
        serializer = TrainingSerializer(data=data)
        if serializer.is_valid():
            serializer.save(cv=cv)  # assuming Training has a ForeignKey to User
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def get(self, request, format=None, *args, **kwargs):
        user_id = self.kwargs.get('userid')

        try:
            trainings = Training.objects.filter(cv__user__id=user_id)
        except Training.DoesNotExist:
            return Response({"error": "Training not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = TrainingSerializer(trainings, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def put(self, request, format=None, *args, **kwargs):
        training_id = self.kwargs.get('trainingid')

        try:
            training = Training.objects.get(pk=training_id)
        except Training.DoesNotExist:
            return Response({'error': 'Training not found'}, status=status.HTTP_404_NOT_FOUND)

        serializer = TrainingSerializer(training, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, format=None, *args, **kwargs):
        training_id = self.kwargs.get('trainingid')
        print("DELETE request for training_id =", training_id)

        try:
            training = Training.objects.get(pk=training_id)
            training.delete()
            return Response({'message': 'Training deleted successfully.'}, status=status.HTTP_204_NO_CONTENT)
        except Training.DoesNotExist:
            return Response({'error': 'Training not found'}, status=status.HTTP_404_NOT_FOUND)
        




class DigitalCompetencieAPI(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, format=None, *args, **kwargs):
        user_id = self.kwargs.get('userid')
        data = request.data

        try:
            cv = CV.objects.get(user__id=user_id)
        except CV.DoesNotExist:
            return Response({"error": "CV not found for this user."}, status=status.HTTP_404_NOT_FOUND)
        
        serializer = DigitalCompetencieSerializer(data=data)
        if serializer.is_valid():
            serializer.save(cv=cv)  # assuming DigitalCompetencie has a ForeignKey to User
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def get(self, request, format=None, *args, **kwargs):
        user_id = self.kwargs.get('userid')

        try:
            digitalcompetencies = DigitalCompetencie.objects.filter(cv__user__id=user_id)
        except DigitalCompetencie.DoesNotExist:
            return Response({"error": "Digitalcompetencie not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = DigitalCompetencieSerializer(digitalcompetencies, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def put(self, request, format=None, *args, **kwargs):
        digitalcompetencie_id = self.kwargs.get('digitalcompetencieid')

        try:
            digitalcompetencie = DigitalCompetencie.objects.get(pk=digitalcompetencie_id)
        except DigitalCompetencie.DoesNotExist:
            return Response({'error': 'Digitalcompetencie not found'}, status=status.HTTP_404_NOT_FOUND)

        serializer = DigitalCompetencieSerializer(digitalcompetencie, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    

    def delete(self, request, format=None, *args, **kwargs):
        digitalcompetencie_id = self.kwargs.get('digitalcompetencieid')
        print("DELETE request for digitalcompetencie_id =", digitalcompetencie_id)

        try:
            digitalcompetencie = DigitalCompetencie.objects.get(pk=digitalcompetencie_id)
            digitalcompetencie.delete()
            return Response({'message': 'Digitalcompetencie deleted successfully.'}, status=status.HTTP_204_NO_CONTENT)
        except DigitalCompetencie.DoesNotExist:
            return Response({'error': 'Digitalcompetencie not found'}, status=status.HTTP_404_NOT_FOUND)
        

class LanguageLevelsApi(APIView):
    permission_classes = [IsAuthenticated]  

    def get(self, request):
        levels = [label for _, label in LANGUAGE_LEVEL_CHOICES]
        return Response(levels)
    
class LanguageAPI(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, format=None, *args, **kwargs):
        user_id = self.kwargs.get('userid')
        data = request.data

        try:
            cv = CV.objects.get(user__id=user_id)
        except CV.DoesNotExist:
            return Response({"error": "CV not found for this user."}, status=status.HTTP_404_NOT_FOUND)
        
        serializer = LanguageSerializer(data=data)
        if serializer.is_valid():
            serializer.save(cv=cv)  # assuming Language has a ForeignKey to User
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def get(self, request, format=None, *args, **kwargs):
        user_id = self.kwargs.get('userid')

        try:
            languages = Language.objects.filter(cv__user__id=user_id)
        except Language.DoesNotExist:
            return Response({"error": "Language not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = LanguageSerializer(languages, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def put(self, request, format=None, *args, **kwargs):
        language_id = self.kwargs.get('languageid')

        try:
            language = Language.objects.get(pk=language_id)
        except Language.DoesNotExist:
            return Response({'error': 'Language not found'}, status=status.HTTP_404_NOT_FOUND)

        serializer = LanguageSerializer(language, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, format=None, *args, **kwargs):
        language_id = self.kwargs.get('languageid')
        print("DELETE request for language_id =", language_id)

        try:
            language = Language.objects.get(pk=language_id)
            language.delete()
            return Response({'message': 'Language deleted successfully.'}, status=status.HTTP_204_NO_CONTENT)
        except Language.DoesNotExist:
            return Response({'error': 'Language not found'}, status=status.HTTP_404_NOT_FOUND)
        


class SkillAPI(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, format=None, *args, **kwargs):
        user_id = self.kwargs.get('userid')
        data = request.data

        try:
            cv = CV.objects.get(user__id=user_id)
        except CV.DoesNotExist:
            return Response({"error": "CV not found for this user."}, status=status.HTTP_404_NOT_FOUND)
        
        serializer = SkillSerializer(data=data)
        if serializer.is_valid():
            serializer.save(cv=cv)  # assuming Skill has a ForeignKey to User
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def get(self, request, format=None, *args, **kwargs):
        user_id = self.kwargs.get('userid')

        try:
            skills = Skill.objects.filter(cv__user__id=user_id)
        except Skill.DoesNotExist:
            return Response({"error": "Skill not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = SkillSerializer(skills, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def put(self, request, format=None, *args, **kwargs):
        skill_id = self.kwargs.get('skillid')

        try:
            skill = Skill.objects.get(pk=skill_id)
        except Skill.DoesNotExist:
            return Response({'error': 'Skill not found'}, status=status.HTTP_404_NOT_FOUND)

        serializer = SkillSerializer(skill, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, format=None, *args, **kwargs):
        skill_id = self.kwargs.get('skillid')
        print("DELETE request for skill_id =", skill_id)

        try:
            skill = Skill.objects.get(pk=skill_id)
            skill.delete()
            return Response({'message': 'Skill deleted successfully.'}, status=status.HTTP_204_NO_CONTENT)
        except Skill.DoesNotExist:
            return Response({'error': 'Skill not found'}, status=status.HTTP_404_NOT_FOUND)

class HTMLTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.result = []

    def handle_data(self, d):
        self.result.append(d)

    def get_text(self):
        return ''.join(self.result).strip()

def convert_html_to_plain_text(html_string: str) -> str:
    """
    Converts HTML string to plain text.
    """
    parser = HTMLTextExtractor()
    parser.feed(html_string)
    return parser.get_text()     
class GenerateCVPdf(APIView):
    def prepare_cv_context(self, user, cv):
    
    # Helper function to format dates
        def format_date_range(start_date, end_date=None):
            start_str = start_date.strftime("%b %Y") if start_date else ""
            if end_date:
                end_str = end_date.strftime("%b %Y")
                return f"{start_str} - {end_str}"
            else:
                return f"{start_str} - Present"
        
        # Basic user info
        name = f"{user.firstname or ''} {user.lastname or ''}".strip()
        
        # Contact information
        phone = user.tel if user.tel else None
        email = user.email
        website = "https://www.zum-it.com/"
        location = user.address if user.address else None
        
        # Profile photo for logo (if exists)
        # logo_url = user.profile_photo.url if user.profile_photo else None
        
        # Job title and description
        job_title = user.position if user.position else None
        description = convert_html_to_plain_text(cv.summary) if cv.summary else None
        
        # Digital competencies
        digital_competencies = [comp.competencie for comp in cv.digital_competencies.all()]
        
        # Skills
        skills = [skill.skill for skill in cv.skills.all()]
        
        # Languages with levels
        languages = []
        for lang in cv.languages.all():
            languages.append({
                'name': lang.language,
                'level': lang.language_level
            })
        
        # Certifications
        certifications = []
        for cert in cv.certifications.all():
            certifications.append({
                'title': cert.name,
                'date': f"{cert.issue_date.strftime('%b %Y')} - {cert.issued_by}"
            })
        
        # Experience
        experiences = []
        for exp in cv.experiences.all().order_by('-start_date'):
            # Check if current job (no end_date)
            is_current = exp.end_date is None
            
            # Create tags from available fields
            tags = []
            if exp.customer:
                tags.append(exp.customer)
            if exp.project:
                tags.append(exp.project)
            if exp.industry:
                tags.append(exp.industry)
            
            experiences.append({
                'position': exp.position,
                'company': exp.company,
                'period': format_date_range(exp.start_date, exp.end_date),
                'location': exp.country,
                'is_current': is_current,
                'tags': tags,
                'description': convert_html_to_plain_text(exp.description)
            })
        
        # Education
        education = []
        for edu in cv.educations.all().order_by('-start_date'):
            education.append({
                'degree': f"{edu.degree} in {edu.field_of_study}",
                'institution': edu.institution,
                'period': format_date_range(edu.start_date, edu.end_date),
                'location': None  # Add location field to Education model if needed
            })
        
        # Training
        training = []
        for train in cv.trainings.all().order_by('-start_date'):
            training.append({
                'course': train.training_name,
                'institution': train.provider,
                'period': format_date_range(train.start_date, train.end_date)
            })
        
        return {
            'name': name,
            'job_title': job_title,
            'description': description,
            'phone': phone,
            'email': email,
            'website': website,
            'location': location,
            'application_competencies': digital_competencies,
            'skills': skills,
            'languages': languages,
            'certifications': certifications,
            'experiences': experiences,
            'education': education,
            'training': training,
        }
    
    def get(self, request, user_id):
        cv = get_object_or_404(CV, user__id=user_id)
        #if request.user.id != user_id and not getattr(request.user, 'is_staff', False):
            #return Response({'detail': 'You may only generate your own CV.'}, status=403)
        context = self.prepare_cv_context(cv.user, cv)
        
        # Load HTML template
        template = get_template("cv_template.html")
        html_string = template.render(context)
        
        # Use template folder as base_url so relative paths work
        template_dir = os.path.join(settings.BASE_DIR, 'cv', 'templates')  # adjust path if needed
        pdf_file = HTML(string=html_string, base_url=template_dir).write_pdf()
        
        response = HttpResponse(pdf_file, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{context["name"].replace(" ", "_")}_CV.pdf"'
        return response
