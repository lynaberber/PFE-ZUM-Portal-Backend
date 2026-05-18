from django.db import models 
from django.contrib.auth.models import(AbstractBaseUser,BaseUserManager,PermissionsMixin)
from rest_framework_simplejwt.tokens import RefreshToken 
from django.contrib.auth.models import Permission
from django.utils import timezone
from django.conf import settings
from datetime import timedelta
from decimal import Decimal


PROJECT_MANAGER = 'Project Manager'
TALENT_MANAGER = 'Talent Manager'
SIMPLE_USER = 'Simple User'
ADMIN = 'Admin'
SCRUM_MASTER = 'Scrum Master'
RESOURCE_MANAGER='Resource Manager'
ACADEMY_MANAGER='Academy Manager'

ROLES_CHOICES = [
    (PROJECT_MANAGER, 'Project Manager'),
    (SIMPLE_USER, 'Simple User'),
    (ADMIN, 'Admin'),
    (TALENT_MANAGER, 'Talent Manager'),
    (SCRUM_MASTER, 'Scrum Master'),
    (RESOURCE_MANAGER, 'Resource Manager'),
    (ACADEMY_MANAGER, 'Academy Manager'),
]


class UserManager(BaseUserManager):
    def create_user(self, email, role, password=None):
        if email is None:
            raise TypeError('Users should have an email')

        user = self.model(role=role, email=self.normalize_email(email))
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None):
        if password is None:
            raise TypeError('Password should not be None')

        user = self.create_user(email, 'Admin', password)
        user.is_superuser = True
        user.is_staff = True
        user.save(using=self._db)
        return user


class Role(models.Model):
    name = models.CharField(max_length=255,choices=ROLES_CHOICES,default=SIMPLE_USER) 
    permissions = models.ManyToManyField(Permission, blank=True)

    def has_permission(self, perm):
        return self.permissions.filter(codename=perm).exists()


class User(AbstractBaseUser):

    ACTIVE = 'Active'
    INACTIVE = 'Inactive'
    STATUS_CHOICES = [
        (INACTIVE, "Inactive"),
        (ACTIVE, "Active")
    ]

    MARRIED = 'Married'
    SINGLE = 'Single'
    DIVORCED = 'Divorced'
    MARITAL_STATUS_CHOICES = [
        (SINGLE, "Single"),
        (MARRIED, "Married"),
        (DIVORCED, "Divorced")
    ]

    MALE = 'Male'
    FEMALE = 'Female'
    GENDER_CHOICES = [
        (FEMALE, "Female"),
        (MALE, "Male")
    ]

    firstname=models.CharField(max_length=255,null=True)  
    lastname=models.CharField(max_length=255,null=True)  
    role= models.ForeignKey(Role, on_delete=models.SET_NULL, null=True,blank=True)
    email=models.EmailField(max_length=255,unique=True)
    ttamount=models.FloatField(null=False,blank=False,default=2)
    dayoffamount=models.FloatField(null=False,blank=False,default=24)
    exitamount=models.FloatField(null=False,blank=False,default=22)
    tel=models.CharField(max_length=255,null=True, blank=True,default='')
    position=models.CharField(max_length=255,null=True, blank=True,default='')
    profile_photo = models.ImageField(upload_to='profile_photos/')
    joining_date = models.DateField(default=timezone.now)
    birthday_date = models.DateField(null=True, blank=True) 
    address = models.CharField(max_length=255, null=True, blank=True,default='') 
    gender = models.CharField(max_length=10,choices=GENDER_CHOICES,blank=True,default='')
    id_card = models.CharField(max_length=8 ,null=True, blank=True,default='')
    seniority = models.FloatField(default=0)

    # ===============================
    # Leave Management Balances (FDD)
    # ===============================
    leave_balance = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('0.00')
    )

    recovery_balance = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('0.00')
    )

    exit_balance = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('0.00')
    )

    current_type_of_contract = models.CharField(max_length=255,null=True, blank=True,default='')
    social_security_number = models.CharField(max_length=32 ,null=True, blank=True,default='')
    marital_status = models.CharField(max_length=255,choices=MARITAL_STATUS_CHOICES,blank=True,default='')
    current_salary = models.FloatField(default=0)

    status = models.CharField(max_length=255,choices=STATUS_CHOICES,null=True,default=ACTIVE)
    departure_date =  models.DateField(null=True, blank=True)
    departure_reason = models.CharField(max_length=255,null=True)

    bank_name = models.CharField(max_length=64, default='', blank=True)
    rib = models.CharField(max_length=20, default='', blank=True)

    passport_no = models.CharField(max_length=32, default='', null=True,blank=True)
    passport_exp_date = models.DateField(null=True, blank=True)
    nationality = models.CharField(max_length=32, default="Tunisian",blank=True)
    last_wr_reset = models.DateField(null=True, blank=True) # Point #32: Weekly reset
    assets = models.ManyToManyField('UserAsset', related_name='users')

    has_set_password = models.BooleanField(default=True)
    password_expiration_date = models.DateTimeField(null=True) 

    USERNAME_FIELD ='email'  
    REQUIRED_FIELDS =['role'] 

    objects = UserManager() 

    def __str__(self): 
        return self.email 

    def tokens(self): 
        refresh=RefreshToken.for_user(self) 
        return {
            'refresh':str(refresh),  
            'access':str(refresh.access_token) 
        }

    def set_temporary_password(self, raw_password, days_valid=2):
        self.set_password(raw_password)
        self.has_set_password = False
        self.password_expiration_date = timezone.now() + timedelta(days=days_valid)
    
    def set_new_password(self, raw_password):
        self.set_password(raw_password)
        self.has_set_password = True
        self.password_expiration_date = None


def default_warranty():
    return timezone.now() + timedelta(days=365)


class UserAsset(models.Model):

    ASSET_TYPES = [
        ('Laptop', 'Laptop'),
        ('Mouse', 'Mouse'),
        ('Phone', 'Phone'),
        ('Headset', 'Headset'),
        ('SIM Card', 'SIM Card'),
        ('Licence', 'Licence'),
    ]

    asset = models.CharField(max_length=100, choices=ASSET_TYPES)
    assigned_to = models.ForeignKey(User, on_delete=models.CASCADE, related_name="user_assets")
    serial_number = models.CharField(max_length=100, default='')
    brand = models.CharField(max_length=100, default='')
    vendor = models.CharField(max_length=100, default='')
    cost = models.FloatField(default=0)
    assigned_date = models.DateTimeField(default=timezone.now)
    warranty = models.DateField(default=default_warranty)

    class Meta:
        unique_together = ['asset', 'assigned_to']

    def save(self, *args, **kwargs):
        if not self.pk:
            self.assigned_date = timezone.now()
            self.warranty = default_warranty()
        super().save(*args, **kwargs)