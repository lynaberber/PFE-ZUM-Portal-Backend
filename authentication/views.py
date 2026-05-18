from django.utils import timezone
from django.contrib.auth.models import Permission
from django.db import IntegrityError
from django.shortcuts import get_object_or_404
from rest_framework.generics import GenericAPIView,UpdateAPIView,ListAPIView,RetrieveUpdateDestroyAPIView
from django.views.generic import View
from rest_framework.views import APIView
from rest_framework import status
from rest_framework import generics,status
from .serializers import  AssetAssignmentSerializer, LoginSerializer, ResetPasswordSerializer, UpdateUserSerilaizer, UserAssetUpdateSerializer, UserDataBaseSerializer,userSerializer,Registerserilaizer,ChangePasswordSerializer,UserSerializerWithImage,ProfileSerializer,AddAssetToUserSerializer,AllRoleSerializer,ResetPasswordTokenSerializer
from rest_framework.response import Response
from django.contrib.auth.tokens import default_token_generator
from .models import  User, UserAsset,ROLES_CHOICES,Role
from django.core.mail import EmailMultiAlternatives
from django.http import JsonResponse
from django.conf import settings
from rest_framework.permissions import IsAuthenticated
from .permissions import CanChangeUser,CanDeleteUser,CanViewUser,CanChangeRole,CanViewRole,CanAddUser,CanAddUserAsset,CanChangeUserAsset,CanDeleteUserAsset
from timesheet.settings import FRONTENDURL
from django.core import signing
from django.core.signing import SignatureExpired, BadSignature
from threading import Thread
from project.models import Project
from django.utils.crypto import get_random_string


#region           Users      #

class updateDestroyUserApiView(RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated]
    queryset = User.objects.all()
    serializer_class = UpdateUserSerilaizer
    lookup_field = "id"

    def put(self, request, *args, **kwargs):
        self.check_permissions(request)
        return self.partial_update(request, *args, **kwargs)

    def patch(self, request, *args, **kwargs):
        self.check_permissions(request)
        return self.partial_update(request, *args, **kwargs)
    def delete(self, request, *args, **kwargs):
        #self.permission_classes = [CanDeleteUser]
        self.check_permissions(request)

        user = self.get_object()
        # Check if user is linked to any project in any way
        is_project_manager = Project.objects.filter(project_manager=user).exists()
        is_scrum_master = Project.objects.filter(scrum_master=user).exists()
        is_assigned = Project.objects.filter(assigned_to=user).exists()

        if is_project_manager or is_scrum_master or is_assigned:
            return Response(status=status.HTTP_400_BAD_REQUEST)
        user.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    

class ChangePassword(UpdateAPIView):
    authentication_classes = []
    serializer_class = ChangePasswordSerializer
    def put(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = request.data['email']
        password = request.data['password']

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=status.HTTP_404_NOT_FOUND)

        user.set_new_password(password)
        user.save()

        return Response({
            "detail": "Password updated successfully."
        }, status=status.HTTP_200_OK)

class ResetPasswordTokenView(APIView):
    authentication_classes = []

    def put(self, request):
        serializer = ResetPasswordTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({'message': 'Password updated successfully'}, status=status.HTTP_200_OK)

    
    
class GetAllUser(ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = userSerializer
    queryset = User.objects.all()
    
    def get_queryset(self):
        return self.queryset.all()


class GetAllRoles(ListAPIView):
    queryset = Role.objects.all().order_by('id')
    serializer_class = AllRoleSerializer


class UpdateRolePermissionsView(APIView):
    permission_classes = [IsAuthenticated]

    def put(self, request, role_id):

        #self.permission_classes = [CanChangeRole]
        self.check_permissions(request)
        
        permission_codenames = request.data

        try:
            role = Role.objects.get(id=role_id)
        except Role.DoesNotExist:
            return Response({'error': 'Role does not exist'}, status=status.HTTP_404_NOT_FOUND)

        # Fetch permissions based on codenames
        permissions = Permission.objects.filter(codename__in=permission_codenames)
        
        # Check if all provided codenames are valid
        valid_permission_codenames = set(permissions.values_list('codename', flat=True))
        invalid_codenames = set(permission_codenames) - valid_permission_codenames
        
        if invalid_codenames:
            return Response({'error': f'Invalid permission codenames: {", ".join(invalid_codenames)}'}, status=status.HTTP_400_BAD_REQUEST)
        
        role.permissions.set(permissions)
        role.save()
        
        return Response({'status': 'permissions updated', 'role': role.name}, status=status.HTTP_200_OK)
    

class RoleListView(ListAPIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):

        roles = ROLES_CHOICES  # Fetch roles from your User model
        return Response(roles)

class FetchAllUserByRole(ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = UserSerializerWithImage
    def get_queryset(self):
        return User.objects.all()

class GetAllUsers(ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = UserDataBaseSerializer
    queryset = User.objects.all().order_by('id')
    def get_queryset(self):
        return self.queryset.all()
    
class getUserApiView(RetrieveUpdateDestroyAPIView):
    permission_classes=[IsAuthenticated]
    queryset=User.objects.all()
    serializer_class = userSerializer
    lookup_field="id"
    def get_queryset(self):
        return self.queryset

    def put(self, request, *args, **kwargs):
        return self.partial_update(request, *args, **kwargs)
    


class LoginAPIView(generics.GenericAPIView):
    serializer_class=LoginSerializer
    def post(self,request):
        serializer= self.serializer_class(data=request.data,context={'request': request})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data.get('has_set_password') == False:
            expiration_date = data.get('password_expiration_date')
            if expiration_date and timezone.now() > expiration_date:
            # Password expired
                return Response({"detail":"Your auto-generated password has expired"}, status=401)
            else:
            # Password still valid but must be changed
                return Response({
                    "requires_password_setup": True,
                    "email": data.get('email')
                }, status=202)
            
        return Response(serializer.data,status=status.HTTP_200_OK)


def generate_token(email, purpose):
    data = {'email': email, 'purpose': purpose}
    return signing.dumps(data)

def send_email_async(subject, body, to):
    def _send():
        email = EmailMultiAlternatives(subject=subject, body=body, to=to)
        email.attach_alternative(body, "text/html")
        email.send()
    Thread(target=_send).start()

class RegisterUserViaEmail(GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = Registerserilaizer

    def post(self, request):
        password =get_random_string(length=12) # ✅ Generate password
        
        data = request.data.copy()
        data['password'] = password
        
        serializer = self.serializer_class(data=data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()  # creates the user
        
        send_welcome_email(user,password)
        return Response(data, status = status.HTTP_201_CREATED)
    
class ResendTemporaryPasswordAPIView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]

    def get(self, request,id):

        try:
            user = User.objects.get(id=id)
        except User.DoesNotExist:
            return Response(
                {"detail": "User does not exist."},
                status=status.HTTP_404_NOT_FOUND
            )

        # Ensure user had a temp password before
        if user.has_set_password:
            return Response(
                {"detail": "This user already has a permanent password."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Ensure it's actually expired
        if user.password_expiration_date and timezone.now() < user.password_expiration_date:
            return Response(
                {"detail": "Temporary password has not expired yet."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Generate new temporary password
        new_password = get_random_string(length=12)
        user.set_temporary_password(new_password, days_valid=2)
        user.save()

        # Resend email
        send_welcome_email(user, new_password)

        return Response(
            {"detail": "A new temporary password has been sent to your email."},
            status=status.HTTP_200_OK
        )


class ResetPasswordViaEmailView(GenericAPIView):
    authentication_classes = []
    serializer_class = ResetPasswordSerializer

    def post(self, request):
        # Validate user input
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data.get('email')

        # Find the user with the provided email
        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return Response({'Please verify your credentials.'}, status=status.HTTP_404_NOT_FOUND)
        
        if(not user.has_set_password) :
             return Response({'Please Continue Your Regestraion'}, status=status.HTTP_400_BAD_REQUEST)
        

        # Generate a password reset token
        token = generate_token(email,"reset")
        # random_password = User.objects.make_random_password()

        #user.set_password(random_password)
        #user.save()

        # Create a password reset link
        current_site = FRONTENDURL
        relativelink = '/authentication/reset-password/'+token
        absurl = current_site + relativelink
        name = user.firstname +' '+ user.lastname

        # Compose the email
        email_body = f'''<html>
                    <head>
                        <meta http-equiv='Content-Type' content='text/html; charset=utf-8'/>
                    </head>
                    <body>
                        <div class=''>
                            <div style='background:#f9f9f9'>
                                <div style='margin:0px auto;max-width:640px;background:transparent'>
                                    <table role='presentation' cellpadding='0' cellspacing='0' style='font-size:0px;width:100%;background:transparent' align='center' border='0'>
                                        <tbody>
                                            <tr>
                                                <td style='text-align:center;vertical-align:top;direction:ltr;font-size:0px;padding:40px 0px'>
                                                    <div aria-labelledby='mj-column-per-100' class='m_4819380286727024960mj-column-per-100' style='vertical-align:top;display:inline-block;direction:ltr;font-size:13px;text-align:left;width:100%'>
                                                        <table role='presentation' cellpadding='0' cellspacing='0' width='100%' border='0'>
                                                            <tbody>
                                                                <tr>
                                                                    <td style='word-break:break-word;font-size:0px;padding:0px' align='center'>
                                                                        <table role='presentation' cellpadding='0' cellspacing='0' style='border-collapse:collapse;border-spacing:0px' align='center' border='0'>
                                                                            <tbody>
                                                                                <tr>
                                                                                    <td style='width:138px'/>
                                                                                </tr>
                                                                            </tbody>
                                                                        </table>
                                                                    </td>
                                                                </tr>
                                                            </tbody>
                                                        </table>
                                                    </div>
                                                </td>
                                            </tr>
                                        </tbody>
                                    </table>
                                </div>
                                <div style='max-width:640px;margin:0 auto;border-radius:4px;overflow:hidden'>
                                    <div style='margin:0px auto;max-width:640px;background:#ffffff'>
                                        <table role='presentation' cellpadding='0' cellspacing='0' style='font-size:0px;width:100%;background:#ffffff' align='center' border='0'>
                                            <tbody>
                                                <tr>
                                                    <td style='text-align:center;vertical-align:top;direction:ltr;font-size:0px;padding:40px 50px'>
                                                        <table role='presentation' cellpadding='0' cellspacing='0' width='100%' border='0'>
                                                            <tbody>
                                                                <tr>
                                                                    <td style='word-break:break-word;font-size:0px;padding:0px'>
                                                                        <div style='color:#737f8d;font-family:Whitney,Helvetica Neue,Helvetica,Arial,Lucida Grande,sans-serif;font-size:16px;line-height:24px;text-align:left'>
                                                                            <h2 style='font-family:Whitney,Helvetica Neue,Helvetica,Arial,Lucida Grande,sans-serif;font-weight:500;font-size:20px;color:#4f545c;letter-spacing:0.27px' align='center'>
                                                                                <b>Reset Your Password {name}</b>
                                                                            </h2>
                                                                        </div>
                                                                    </td>
                                                                </tr>
                                                                <tr>
                                                                    <td style='word-break:break-word;font-size:0px;padding:30px 0px'>
                                                                        <p style='font-size:1px;margin:0px auto;border-top:1px solid #dcddde;width:100%'/>
                                                                    </td>
                                                                </tr>
                                                                <tr>
                                                                    <td style='word-break:break-word;font-size:0px;padding:0px'>
                                                                        <div style='color:#737f8d;font-family:Whitney,Helvetica Neue,Helvetica,Arial,Lucida Grande,sans-serif;font-size:16px;line-height:24px;text-align:left'>
                                                                            <p align='center'>Click on this button to reset your password</p>
                                                                        </div>
                                                                    </td>
                                                                </tr>
                                                                <tr>
                                                                    <td style='word-break:break-word;font-size:0px;padding:10px 25px;padding-top:20px' align='center'>
                                                                        <table role='presentation' cellpadding='0' cellspacing='0' style='border-collapse:separate' align='center' border='0'>
                                                                            <tbody>
                                                                                <tr>
                                                                                    <td style='border:none;border-radius:3px;color:white;padding:15px 19px' align='center' valign='middle'>
                                                                                        <div align='center'>
                                                                                            <a href="{absurl}" target="_blank" style="padding: 12px 24px;
                                                                                                        background-color: #4b71ed;
                                                                                                        color: #ffffff;
                                                                                                        text-decoration: none;
                                                                                                        border-radius: 34px;
                                                                                                        font-size: 16px;
                                                                                                        font-weight: 400;
                                                                                                        display: inline-block;">
                                                                                                Reset Password
                                                                                            </a>
                                                                                        </div>
                                                                                    </tr>
                                                                                </tbody>
                                                                            </table>
                                                                        </td>
                                                                    </tr>
                                                                </tbody>
                                                            </table>
                                                        </td>
                                                    </tr>
                                                </tbody>
                                            </table>
                                        </div>
                                    </div>
                                    <div style='margin:0px auto;max-width:640px;background:transparent'>
                                        <table role='presentation' cellpadding='0' cellspacing='0' style='font-size:0px;width:100%;background:transparent' align='center' border='0'>
                                            <tbody>
                                                <tr>
                                                    <td style='text-align:center;vertical-align:top;direction:ltr;font-size:0px;padding:20px 0px'>
                                                        <div aria-labelledby='mj-column-per-100' class='m_4819380286727024960mj-column-per-100' style='vertical-align:top;display:inline-block;direction:ltr;font-size:13px;text-align:left;width:100%'>
                                                            <table role='presentation' cellpadding='0' cellspacing='0' width='100%' border='0'>
                                                                <tbody>
                                                                    <tr>
                                                                        <td style='word-break:break-word;font-size:0px;padding:0px' align='center'>
                                                                            <div style='color:#99aab5;font-family:Whitney,Helvetica Neue,Helvetica,Arial,Lucida Grande,sans-serif;font-size:12px;line-height:24px;text-align:center'>
                                                                                <strong>Copyright &copy; ZUM-IT</strong>
                                                                                <br>Sent with &#10084; from ZUM-PORTAL.</div>
                                                                            </td>
                                                                        </tr>
                                                                    </tbody>
                                                                </table>
                                                            </div>
                                                        </td>
                                                    </tr>
                                                </tbody>
                                            </table>
                                        </div>
                                    </div>
                                </div>
                            </body>
                        </html>'''

        data = {
            'email_body': email_body,
            'email_to': email,
            'email_subject': 'Password Reset Request',
        }

        # Send the email
        email = EmailMultiAlternatives(
            subject=data['email_subject'],
            body=data['email_body'],
            to=[data['email_to']],
        )
        email.attach_alternative(email_body, "text/html")
        email.send()

        return Response({'detail': 'Password reset email sent successfully.'}, status=status.HTTP_200_OK)    
    
class VerifyEmailTokenView(APIView):
    def get(self, request, token):
        try:
            # Decode data without checking expiration yet
            data = signing.loads(token, max_age=None)

            purpose = data.get('purpose')
            email = data.get('email')

            # Choose expiry based on purpose
            if purpose == 'register':
                max_age = 60 * 60 * 48  # 48 hours
            elif purpose == 'reset':
                max_age = 60 * 60 * 2  # 2 hours
            else:
                return Response({'error': 'Invalid token purpose'}, status=400)

            # Now enforce expiry
            data = signing.loads(token, max_age=max_age)  # Re-decode with expiry enforced

            # Continue your logic
            user = User.objects.get(email=email)
            return Response({'message': f'{purpose} token valid', 'email': email})

        except SignatureExpired:
            return Response({'error': 'Token has expired'}, status=400)
        except (BadSignature, User.DoesNotExist):
            return Response({'error': 'Invalid token'}, status=400)


class UserProfileDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated]
    queryset = User.objects.all()
    serializer_class = ProfileSerializer


class UserProfileUpdateView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsAuthenticated]
    queryset = User.objects.all()
    serializer_class = ProfileSerializer

    def put(self, request, *args, **kwargs):
        return self.partial_update(request, *args, **kwargs)

def send_welcome_email(user, password):
    current_site = FRONTENDURL
    relativelink = '/authentication/login/'
    absurl = current_site + relativelink
    email_body = f'''<html>

<head>
<meta http-equiv='Content-Type' content='text/html; charset=utf-8' />
</head>

<body>
<div class=''>
    <div style='background:#f9f9f9'>
        <div style='margin:0px auto;max-width:640px;background:transparent'>
            <table role='presentation' cellpadding='0' cellspacing='0'
                style='font-size:0px;width:100%;background:transparent' align='center' border='0'>
                <tbody>
                    <tr>
                        <td
                            style='text-align:center;vertical-align:top;direction:ltr;font-size:0px;padding:40px 0px'>
                            <div
                                style='vertical-align:top;display:inline-block;direction:ltr;font-size:13px;text-align:left;width:100%'>
                                <table role='presentation' cellpadding='0' cellspacing='0' width='100%' border='0'>
                                    <tbody>
                                        <tr>
                                            <td style='word-break:break-word;font-size:0px;padding:0px'
                                                align='center'>
                                                <table role='presentation' cellpadding='0' cellspacing='0'
                                                    style='border-collapse:collapse;border-spacing:0px'
                                                    align='center' border='0'>
                                                    <tbody>
                                                        <tr>
                                                            <td style='width:138px' />
                                                        </tr>
                                                    </tbody>
                                                </table>
                                            </td>
                                        </tr>
                                    </tbody>
                                </table>
                            </div>
                        </td>
                    </tr>
                </tbody>
            </table>
        </div>

        <div style='max-width:640px;margin:0 auto;border-radius:4px;overflow:hidden'>
            <div style='margin:0px auto;max-width:640px;background:#ffffff'>
                <table role='presentation' cellpadding='0' cellspacing='0'
                    style='font-size:0px;width:100%;background:#ffffff' align='center' border='0'>
                    <tbody>
                        <tr>
                            <td
                                style='text-align:center;vertical-align:top;direction:ltr;font-size:0px;padding:40px 50px'>
                                <table role='presentation' cellpadding='0' cellspacing='0' width='100%' border='0'>
                                    <tbody>
                                        <tr>
                                            <td style='word-break:break-word;font-size:0px;padding:0px'>
                                                <div
                                                    style='color:#737f8d;font-family:Whitney,Helvetica Neue,Helvetica,Arial,Lucida Grande,sans-serif;font-size:16px;line-height:24px;text-align:left'>
                                                    <h2 style='font-weight:500;font-size:20px;color:#4f545c;letter-spacing:0.27px'
                                                        align='center'>
                                                        <b>Welcome to ZUM PORTAL</b>
                                                    </h2>
                                                </div>
                                            </td>
                                        </tr>

                                        <!-- 👇 PASSWORD SECTION INSERTED HERE -->
                                        <tr>
                                            <td style='padding:20px 0;text-align:center'>
                                                <div style="font-family:monospace; text-align:center;">
                                                    <span
                                                        style="font-weight:bold; display:block; margin-bottom:10px;font-size: large;">Your
                                                        password:</span>
                                                    <span style="background:#E4E0E1; padding:10px; border-radius:4px; 
                    font-size:22px; font-weight:bold; display:inline-block; width:100%;">
                                                        {password}
                                                    </span>
                                                </div>
                                            </td>
                                        </tr>
                                        <!-- END PASSWORD SECTION -->

                                        <tr>
                                            <td style='word-break:break-word;font-size:0px;padding:30px 0px'>
                                                <p
                                                    style='font-size:1px;margin:0px auto;border-top:1px solid #dcddde;width:100%'>
                                                </p>
                                            </td>
                                        </tr>

                                        <tr>
                                            <td style='word-break:break-word;font-size:0px;padding:0px'>
                                                <div
                                                    style='color:#737f8d;font-family:Whitney,Helvetica Neue,Helvetica,Arial,Lucida Grande,sans-serif;font-size:16px;line-height:24px;text-align:left'>
                                                    <p align='center'>Click on this button to complete your
                                                        registration</p>
                                                </div>
                                            </td>
                                        </tr>

                                        <tr>
                                            <td style='padding:20px;text-align:center'>
                                                <a href="{absurl}" target="_blank" style="padding: 12px 24px;
                                                            background-color: #4b71ed;
                                                            color: #ffffff;
                                                            text-decoration: none;
                                                            border-radius: 34px;
                                                            font-size: 16px;
                                                            font-weight: 400;
                                                            display: inline-block;">
                                                    Register
                                                </a>
                                            </td>
                                        </tr>

                                    </tbody>
                                </table>
                            </td>
                        </tr>
                    </tbody>
                </table>
            </div>
        </div>

        <div style='margin:0px auto;max-width:640px;background:transparent'>
            <table role='presentation' cellpadding='0' cellspacing='0'
                style='font-size:0px;width:100%;background:transparent' align='center' border='0'>
                <tbody>
                    <tr>
                        <td
                            style='text-align:center;vertical-align:top;direction:ltr;font-size:0px;padding:20px 0px'>
                            <div
                                style='color:#99aab5;font-family:Whitney,Helvetica Neue,Helvetica,Arial,Lucida Grande,sans-serif;font-size:12px;line-height:24px;text-align:center'>
                                <strong>Copyright &copy; ZUM-IT</strong>
                                <br>Sent with &#10084; from ZUM-PORTAL.
                            </div>
                        </td>
                    </tr>
                </tbody>
            </table>
        </div>

    </div>
</div>
</body>

</html>'''
    send_email_async(
        subject='Continue your registration',
        body=email_body,
        to=[user.email]
    )

#endregion           Users      #

#region                   Permissions               #


class AllPermissionsView(View):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        # Get all permissions
        permissions = Permission.objects.all()

        # Get unique model names
        #models = set(permission.content_type.model for permission in permissions)
        target_models = ['timesheet', 'project', 'user', 'customer','events','leave','tt','exitauthorization','attendance','userasset','task','meetingroomreservation','meetingroom']
        models = set(permission.content_type.model for permission in permissions if permission.content_type.model in target_models)
        # Return model names as JSON response
        return JsonResponse({'models': list(models)})
    #  def get(self, request):
    #     # Get all permissions
    #     permissions = Permission.objects.all()

    #     # Group permissions by model
    #     permissions_by_model = {}
    #     for permission in permissions:
    #         content_type = permission.content_type
    #         model_name = content_type.model
    #         if model_name not in permissions_by_model:
    #             permissions_by_model[model_name] = []
    #         permissions_by_model[model_name].append({
    #             'name': permission.name,
    #             'codename': permission.codename,
    #         })

    #     # Serialize permissions data
    #     serialized_permissions = [{'model': model, 'permissions': perms}
    #                                for model, perms in permissions_by_model.items()]

    #     # Return permissions data as JSON response
    #     return JsonResponse({'permissions': serialized_permissions})


#endregion                   Permissions               # 

#region                    Assets               #
class AssetTypesAPIView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self,request):
        asset_types = UserAsset.ASSET_TYPES
        return Response(asset_types)

class AssetAssignmentCreateView(APIView):
    permission_classes = [IsAuthenticated]
    def post(self, request, user_id):
        #self.permission_classes = [CanAddUserAsset]
        self.check_permissions(request)
    
        serializer = AddAssetToUserSerializer(data=request.data)
        if serializer.is_valid():
            asset = serializer.validated_data.get('asset')
            serial_number = serializer.validated_data.get('serial_number')
            brand = serializer.validated_data.get('brand')
            vendor = serializer.validated_data.get('vendor')
            cost = serializer.validated_data.get('cost')

            user = get_object_or_404(User, id=user_id)

            try:
                user_asset = UserAsset.objects.create(
                    asset=asset,
                    serial_number=serial_number,
                    brand=brand,
                    vendor=vendor,
                    cost=cost,
                    assigned_to=user
                )
                return Response({'status': 'asset added'}, status=status.HTTP_201_CREATED)
            except IntegrityError:
                return Response({'error': 'This asset has already been assigned to this user.'}, status=status.HTTP_400_BAD_REQUEST)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class UserAssetsView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request, user_id):
        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return Response({'message': 'User not found'}, status=status.HTTP_404_NOT_FOUND)

        user_assets = UserAsset.objects.filter(assigned_to=user)
        serializer = AssetAssignmentSerializer(user_assets, many=True)
        return Response(serializer.data)

# class AssetAssignmentDetailsView(APIView):
#     def get(self, request, asset_assignment_id):
#         try:
#             asset_assignment = UserAsset.objects.get(id=asset_assignment_id)
#             serializer = UserAssetSerializer(asset_assignment)
#             return Response(serializer.data)
#         except UserAsset.DoesNotExist:
#             return Response({"error": "Asset assignment not found"}, status=404)
        
class UserAssetDetailView(APIView):
    permission_classes = [IsAuthenticated]
    def delete(self, request, user_id, asset_id):
        #self.permission_classes = [CanDeleteUserAsset]
        self.check_permissions(request)

        user_asset = get_object_or_404(UserAsset, assigned_to=user_id, id=asset_id)
        user_asset.delete()
        return Response({"message": "User asset deleted successfully"}, status=status.HTTP_204_NO_CONTENT)

    def put(self, request, user_id, asset_id):
        #self.permission_classes = [CanChangeUserAsset]
        self.check_permissions(request)

        user_asset = get_object_or_404(UserAsset, assigned_to=user_id, id=asset_id)
        serializer = UserAssetUpdateSerializer(user_asset, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

#endregion                   Assets               #

def get_status_choices(request):
    choices = [status[0] for status in User.STATUS_CHOICES]
    return JsonResponse(choices, safe=False)

def get_marital_status_choices(request):
    choices = [status[0] for status in User.MARITAL_STATUS_CHOICES]
    return JsonResponse(choices, safe=False)