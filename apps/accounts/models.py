from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone


class User(AbstractUser):
    class Role(models.TextChoices):
        STUDENT = "student", "Student"
        LECTURER = "lecturer", "Lecturer"
        MODERATOR = "moderator", "Moderator"
        ADMIN = "admin", "Administrator"

    # Optional. Only needed to reset a forgotten password by e-mail. When given it must be unique
    # (ignoring capitals); many accounts may have no e-mail at all (see Meta.constraints).
    email = models.EmailField(blank=True)
    role = models.CharField(max_length=12, choices=Role.choices, default=Role.STUDENT)
    # Set by staff after checking the person is who they say they are.
    is_verified = models.BooleanField(default=False)
    # A student who has been given upload rights (class representative).
    is_class_rep = models.BooleanField(default=False)
    # Class rep access ends on this date (empty = no expiry, e.g. set by an administrator).
    rep_until = models.DateField(null=True, blank=True)
    policy_accepted_at = models.DateTimeField(null=True, blank=True)  # when they agreed at sign-up
    rep_reminded = models.BooleanField(default=False)  # the 'ending soon' reminder was sent
    # Moderators only: the one department they review. Empty = all departments
    # (a global moderator); only an administrator can set this.
    moderator_department = models.ForeignKey(
        "academics.Department", null=True, blank=True, on_delete=models.SET_NULL, related_name="moderators")

    class Meta(AbstractUser.Meta):
        constraints = [
            models.UniqueConstraint(
                Lower("email"), condition=~models.Q(email=""), name="accounts_user_email_unique_when_given"),
        ]

    def save(self, *args, **kwargs):
        # Superusers are always administrators; avoids a staff account with a student role.
        if self.is_superuser:
            self.role = self.Role.ADMIN
        super().save(*args, **kwargs)

    @property
    def is_student(self):
        return self.role == self.Role.STUDENT

    @property
    def is_lecturer(self):
        return self.role == self.Role.LECTURER

    @property
    def is_moderator(self):
        return self.role in (self.Role.MODERATOR, self.Role.ADMIN)

    @property
    def is_platform_admin(self):
        return self.role == self.Role.ADMIN

    @property
    def department(self):
        """The department this person belongs to (students and lecturers)."""
        profile = getattr(self, "student_profile", None) if self.is_student else getattr(self, "lecturer_profile", None)
        return profile.department if profile else None

    @property
    def rep_active(self):
        """Class representative whose access has not run out."""
        return self.is_class_rep and (self.rep_until is None or self.rep_until >= timezone.localdate())

    @property
    def rep_days_left(self):
        if not self.is_class_rep or self.rep_until is None:
            return None
        return (self.rep_until - timezone.localdate()).days

    @property
    def renewal_due(self):
        left = self.rep_days_left
        return left is not None and left <= settings.CLASS_REP_RENEW_WINDOW_DAYS

    @property
    def has_access(self):
        """May use the platform's material at all. Students need approval only
        when REQUIRE_STUDENT_APPROVAL is on."""
        if not self.is_active:
            return False
        if self.role == self.Role.STUDENT:
            return self.is_verified or not settings.REQUIRE_STUDENT_APPROVAL
        return True

    @property
    def can_rate(self):
        if not self.is_active:
            return False
        if self.role == self.Role.STUDENT:
            return self.has_access
        return self.role == self.Role.LECTURER and self.is_verified

    @property
    def can_upload(self):
        """Verified lecturers and verified class representatives only."""
        return self.is_active and self.is_verified and (
            self.role == self.Role.LECTURER or (self.role == self.Role.STUDENT and self.rep_active))

    def moderates_department(self, department_id):
        """Administrators and global moderators: every department. Department
        moderators: only their own."""
        if not self.is_active or not self.is_moderator:
            return False
        if self.role == self.Role.ADMIN or self.moderator_department_id is None:
            return True
        return self.moderator_department_id == department_id

    def __str__(self):
        return self.get_full_name() or self.username


class StudentProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="student_profile")
    campus = models.ForeignKey("academics.Campus", null=True, blank=True, on_delete=models.SET_NULL)
    department = models.ForeignKey("academics.Department", null=True, blank=True, on_delete=models.SET_NULL)
    program = models.ForeignKey("academics.AcademicProgram", null=True, blank=True, on_delete=models.SET_NULL)
    current_level = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Current year/level")
    # Comma-separated keywords used by the recommendation engine (Increment 4).
    interests = models.CharField(max_length=300, blank=True)
    # Used by staff to check that the person is a real student.
    student_id = models.CharField(max_length=30, blank=True)
    section = models.CharField(max_length=30, blank=True, help_text="Class or section, e.g. Year 3 Section 1")

    def interest_list(self):
        return [i.strip().lower() for i in self.interests.split(",") if i.strip()]

    def __str__(self):
        return f"Profile of {self.user}"


class LecturerProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="lecturer_profile")
    campus = models.ForeignKey("academics.Campus", null=True, blank=True, on_delete=models.SET_NULL)
    department = models.ForeignKey("academics.Department", null=True, blank=True, on_delete=models.SET_NULL)
    staff_note = models.CharField(
        max_length=200, blank=True,
        help_text="Details the applicant gives so an admin can verify them")

    def __str__(self):
        return f"Lecturer profile of {self.user}"


class UploadRequest(models.Model):
    """A student asking to become a class representative (upload access)."""
    class Status(models.TextChoices):
        PENDING = "pending", "Waiting"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="upload_requests")
    note = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    decided_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_reason = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["user"], condition=models.Q(status="pending"),
                                    name="one_pending_upload_request_per_user"),
        ]

    def __str__(self):
        return f"Upload request by {self.user} ({self.status})"
