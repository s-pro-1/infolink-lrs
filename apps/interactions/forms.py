from django import forms


class RatingForm(forms.Form):
    value = forms.TypedChoiceField(
        label="Your rating", coerce=int,
        choices=[(5, "5 - Excellent"), (4, "4 - Good"), (3, "3 - Fair"), (2, "2 - Poor"), (1, "1 - Very poor")])
    text = forms.CharField(
        label="Review (optional)", required=False, max_length=1000,
        widget=forms.Textarea(attrs={"rows": 3, "maxlength": 1000}),
        help_text="Say what was useful or missing. Be respectful; moderators can hide reviews.")
