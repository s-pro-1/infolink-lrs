from django import forms
from django.utils import timezone
from django.utils.safestring import mark_safe
from django.contrib.auth.forms import UserCreationForm

from apps.academics.models import AcademicProgram, Campus, Course, Department

from .models import LecturerProfile, StudentProfile, User


class BootstrapMixin:
    def _style(self):
        for f in self.fields.values():
            css = "form-select" if isinstance(f.widget, forms.Select) else "form-control"
            if isinstance(f.widget, forms.CheckboxInput):
                css = "form-check-input"
            f.widget.attrs.setdefault("class", css)


class RegistrationForm(BootstrapMixin, UserCreationForm):
    """Public registration. The role is NOT a form field: it is fixed by the view,
    so nobody can self-assign lecturer, moderator or admin privileges."""
    first_name = forms.CharField(max_length=60)
    last_name = forms.CharField(max_length=60)
    email = forms.EmailField(
        required=False, label="Email (optional)",
        help_text="Only needed if you want to reset a forgotten password yourself. Other students never see it.")
    campus = forms.ModelChoiceField(Campus.objects.filter(is_active=True), required=False)
    department = forms.ModelChoiceField(Department.objects.all(), required=False)
    account_type = forms.ChoiceField(
        choices=[("student", "Student"), ("lecturer", "Lecturer (needs admin verification)")],
        initial="student",
    )
    staff_note = forms.CharField(
        required=False, max_length=200, label="Lecturer verification details",
        help_text="Lecturers only: department or staff details so an administrator can verify you.")

    accept_policies = forms.BooleanField(
        required=True, label="I have read and agree to the privacy notice and the acceptable-use rules",
        help_text=mark_safe('Read the <a href="/privacy/" target="_blank" rel="noopener">privacy notice</a> and the '
                            '<a href="/acceptable-use/" target="_blank" rel="noopener">acceptable-use rules</a> first.'),
        error_messages={"required": "Please tick the box to confirm you accept the rules."})
    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()
        self.fields["username"].label = "Username"
        self.fields["username"].help_text = (
            "Use your student ID if you have one. Letters, digits and . - _ @ + only "
            "(write a slash as a dash). You sign in with it.")

    def clean_email(self):
        email = self.cleaned_data.get("email", "").strip().lower()
        if not email:
            return ""
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data.get("email", "")
        # Hard-coded allow-list: public registration can only yield these two roles.
        user.role = User.Role.LECTURER if self.cleaned_data["account_type"] == "lecturer" else User.Role.STUDENT
        user.is_verified = False
        user.policy_accepted_at = timezone.now()
        if commit:
            user.save()
            if user.is_lecturer:
                LecturerProfile.objects.create(
                    user=user, campus=self.cleaned_data.get("campus"),
                    department=self.cleaned_data.get("department"),
                    staff_note=self.cleaned_data.get("staff_note", ""))
            else:
                StudentProfile.objects.create(
                    user=user, campus=self.cleaned_data.get("campus"),
                    department=self.cleaned_data.get("department"))
        return user


class StudentProfileForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = StudentProfile
        fields = ("campus", "department", "program", "current_level", "interests")
        help_texts = {"interests": "Comma-separated topics, e.g. databases, networking, python"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()
        self.fields["program"].queryset = AcademicProgram.objects.select_related("department")

    def clean(self):
        data = super().clean()
        dept, program = data.get("department"), data.get("program")
        if dept and program and program.department_id != dept.id:
            self.add_error("program", "This program does not belong to the selected department.")
        return data


class CourseSelectionForm(forms.Form):
    courses = forms.ModelMultipleChoiceField(
        queryset=Course.objects.none(), required=False, widget=forms.CheckboxSelectMultiple)

    def __init__(self, *args, department=None, **kwargs):
        super().__init__(*args, **kwargs)
        qs = Course.objects.filter(is_active=True).select_related("department")
        if department:
            qs = qs.filter(department=department)
        self.fields["courses"].queryset = qs


class UserNamesForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()
        self.fields["email"].required = False
        self.fields["email"].label = "Email (optional)"

    def clean_email(self):
        email = self.cleaned_data.get("email", "").strip().lower()
        if not email:
            return ""
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email
