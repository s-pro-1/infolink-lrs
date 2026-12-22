from django import forms
from django.conf import settings
from django.db.models import Case, IntegerField, Value, When

from apps.academics.models import Course

from .models import Resource, ResourceCategory
from .services import over_upload_limit
from .validators import ALLOWED_LABEL, validate_upload
from .video import parse_youtube_url


class ResourceUploadForm(forms.ModelForm):
    file = forms.FileField(
        label="File",
        help_text="",  # filled in __init__ (depends on settings)
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,.doc,.docx,.ppt,.pptx,.txt"}),
    )
    tags = forms.CharField(required=False, max_length=200, label="Tags",
                           help_text="Optional. Separate with commas, for example: midterm, sql, 2024")
    declaration = forms.BooleanField(
        label="I have the right to share this material and it is relevant to the course.",
        error_messages={"required": "Please confirm you have the right to share this file."})

    class Meta:
        model = Resource
        fields = ("title", "course", "category", "description")
        labels = {"title": "Title"}
        help_texts = {"title": "Leave empty to use the file name."}
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.validated = None
        if "file" in self.fields:
            self.fields["file"].help_text = f"{ALLOWED_LABEL}. Up to {settings.MAX_UPLOAD_MB} MB."
        self.fields["title"].required = False
        self.fields["description"].required = False
        self.fields["category"].queryset = ResourceCategory.objects.filter(is_active=True)

        # Class representatives and lecturers share only into their own department's courses.
        courses = Course.objects.filter(is_active=True).select_related("department").order_by("code")
        profile = getattr(user, "student_profile", None) or getattr(user, "lecturer_profile", None)
        dept_id = getattr(profile, "department_id", None)
        if dept_id:
            courses = courses.filter(department_id=dept_id)
        else:
            courses = courses.none()
            self.fields["course"].help_text = ("Your department is not set. Choose it in your profile "
                                               "(or ask an administrator) to see its courses.")
        self.fields["course"].queryset = courses
        for name, f in self.fields.items():
            w = f.widget
            if isinstance(w, forms.CheckboxInput):
                w.attrs["class"] = "form-check-input"
            elif isinstance(w, forms.Select):
                w.attrs["class"] = "form-select"
            else:
                w.attrs.setdefault("class", "form-control")

    def clean_file(self):
        self.validated = validate_upload(self.cleaned_data["file"])
        return self.cleaned_data["file"]

    def clean(self):
        data = super().clean()
        if self.user is not None and over_upload_limit(self.user):
            raise forms.ValidationError(
                f"You have reached the limit of {settings.UPLOADS_PER_HOUR} uploads per hour. Please try again later.")
        return data


class VideoSubmitForm(ResourceUploadForm):
    """Share a YouTube link. Same fields as a document, with a link instead of a file."""
    file = None  # removes the file field inherited from the document form
    video_url = forms.CharField(
        label="YouTube link", max_length=300,
        help_text="Paste the link of a public or unlisted YouTube video. Other websites are not accepted.",
        widget=forms.URLInput(attrs={"placeholder": "https://www.youtube.com/watch?v=..."}))
    declaration = forms.BooleanField(
        label="This video is relevant to the course and I am allowed to share the link.",
        error_messages={"required": "Please confirm the video is relevant and that you may share it."})
    field_order = ["video_url", "title", "course", "category", "description", "tags", "declaration"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.video_id = None
        self.fields["title"].help_text = "Leave empty to use the title from YouTube."

    def clean_video_url(self):
        self.video_id = parse_youtube_url(self.cleaned_data["video_url"])
        return self.cleaned_data["video_url"]

    def clean(self):
        data = super().clean()
        course = data.get("course")
        if self.video_id and course and Resource.objects.filter(
                kind=Resource.Kind.VIDEO, course=course, video_id=self.video_id,
                status__in=[Resource.Status.PENDING, Resource.Status.APPROVED, Resource.Status.HIDDEN]).exists():
            self.add_error("video_url", "This video has already been shared for this course.")
        return data
