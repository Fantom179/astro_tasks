from django import forms
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from .models import Profile

class CustomRegistrationForm(forms.ModelForm):
    first_name = forms.CharField(max_length=30, required=True, label='Имя')
    email = forms.EmailField(required=True, label='Электронная почта')
    password1 = forms.CharField(widget=forms.PasswordInput, label='Пароль')
    password2 = forms.CharField(widget=forms.PasswordInput, label='Подтверждение пароля')
    captcha_token = forms.CharField(widget=forms.HiddenInput(), required=False)

    class Meta:
        model = User
        fields = ['first_name', 'email']

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if User.objects.filter(email=email).exists():
            raise ValidationError('Пользователь с такой почтой уже зарегистрирован.')
        return email

    def clean_password2(self):
        password1 = self.cleaned_data.get('password1')
        password2 = self.cleaned_data.get('password2')
        if password1 and password2 and password1 != password2:
            raise ValidationError('Пароли не совпадают.')
        return password2

    def save(self, commit=True):
        user = User(
            username=self.cleaned_data['email'],
            email=self.cleaned_data['email'],
            first_name=self.cleaned_data['first_name']
        )
        user.set_password(self.cleaned_data['password1'])
        if commit:
            user.save()
        return user


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ['city', 'timezone_offset', 'favorite_subject', 'show_stats', 'is_teacher', 'school', 'grade']
        widgets = {
            'grade': forms.NumberInput(attrs={'min': 1, 'max': 11}),
            'favorite_subject': forms.TextInput(attrs={'placeholder': 'Например: Астрономия'}),
            'timezone_offset': forms.Select(choices=Profile._meta.get_field('timezone_offset').choices),
        }
        labels = {
            'school': 'Школа',
            'city': 'Город',
            'grade': 'Класс',
            'favorite_subject': 'Любимый предмет',
            'is_teacher': 'Я учитель',
            'show_stats': 'Показывать мою статистику другим',
            'timezone_offset': 'Часовой пояс (смещение от МСК)',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields:
            self.fields[field].required = False