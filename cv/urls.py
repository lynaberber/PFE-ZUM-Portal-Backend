from django.urls import path
from .views import CVAPI,ExperienceAPI,EducationAPI,CertificationAPI, LanguageLevelsApi,TrainingAPI,DigitalCompetencieAPI,LanguageAPI,SkillAPI,GenerateCVPdf

urlpatterns = [
    # Summary 
    path('summary/<int:userid>/', CVAPI.as_view(), name='cv_api'),
    path('generatepdf/<int:user_id>/', GenerateCVPdf.as_view(), name='cv_generate_api'),


    # Experience 

    path('experience/<int:userid>/', ExperienceAPI.as_view(), name='experience-create-get'),
    path('experience/delete/<int:experienceid>/', ExperienceAPI.as_view(), name='experience-delete'),
    path('experience/update/<int:experienceid>/', ExperienceAPI.as_view(), name='experience-update'),

    
    #Education

    path('education/<int:userid>/', EducationAPI.as_view(), name='education-create-get'),
    path('education/delete/<int:educationid>/', EducationAPI.as_view(), name='education-delete'),
    path('education/update/<int:educationid>/', EducationAPI.as_view(), name='education-update'),

    #Certification

    path('certification/<int:userid>/', CertificationAPI.as_view(), name='certification-create-get'),
    path('certification/delete/<int:certificationid>/', CertificationAPI.as_view(), name='certification-delete'),
    path('certification/update/<int:certificationid>/', CertificationAPI.as_view(), name='certification-update'),

    #Training
    
    path('training/<int:userid>/', TrainingAPI.as_view(), name='training-create-get'),
    path('training/delete/<int:trainingid>/', TrainingAPI.as_view(), name='training-delete'),
    path('training/update/<int:trainingid>/', TrainingAPI.as_view(), name='training-update'),

    #DigitalCompetencie
    
    path('digitalcompetencie/<int:userid>/', DigitalCompetencieAPI.as_view(), name='digitalcompetencie-create-get'),
    path('digitalcompetencie/delete/<int:digitalcompetencieid>/', DigitalCompetencieAPI.as_view(), name='digitalcompetencie-delete'),
    path('digitalcompetencie/update/<int:digitalcompetencieid>/', DigitalCompetencieAPI.as_view(), name='digitalcompetencie-update'),


    #Language
    
    path('language/<int:userid>/', LanguageAPI.as_view(), name='language-create-get'),
    path('language/delete/<int:languageid>/', LanguageAPI.as_view(), name='language-delete'),
    path('language/update/<int:languageid>/', LanguageAPI.as_view(), name='language-update'),
    path('language/level/', LanguageLevelsApi.as_view(), name='language-level'),


    #Skill
    
    path('skill/<int:userid>/', SkillAPI.as_view(), name='skill-create-get'),
    path('skill/delete/<int:skillid>/', SkillAPI.as_view(), name='skill-delete'),
    path('skill/update/<int:skillid>/', SkillAPI.as_view(), name='skill-update'),

]

