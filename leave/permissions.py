from rest_framework.permissions import BasePermission


# ==================================================
# Helper function
# ==================================================
def user_has_perm(user, perm_name):

    # user not logged
    if not user or not user.is_authenticated:
        return False

    # ✅ All authenticated users are granted all permissions
    return True



    
# ==================================================
# Delete LEAVE
# ==================================================

class CanDeleteLeave(BasePermission):
    def has_permission(self, request, view):
        return request.user and request.user.is_authenticated
    

# ==================================================
# CREATE LEAVE
# ==================================================
class CanAddLeave(BasePermission):
    def has_permission(self, request, view):
        return request.user and request.user.is_authenticated


# ==================================================
# UPDATE / EDIT LEAVE
# ==================================================
class CanChangeLeave(BasePermission):
    def has_permission(self, request, view):
        return request.user and request.user.is_authenticated


# ==================================================
# APPROVE LEAVE
# ==================================================
class CanApproveLeave(BasePermission):
    def has_permission(self, request, view):
        return request.user and request.user.is_authenticated


# ==================================================
# ADMIN OR TEAM MANAGER
# ==================================================
class IsAdminOrTM(BasePermission):
    """
    ✅ All authenticated users allowed.
    """

    def has_permission(self, request, view):
        return request.user and request.user.is_authenticated


# ==================================================
# OWNER ONLY (OBJECT LEVEL SECURITY)
# ==================================================
class IsLeaveOwner(BasePermission):

    def has_object_permission(self, request, view, obj):
        # ✅ All authenticated users allowed
        return request.user and request.user.is_authenticated