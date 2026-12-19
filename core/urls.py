"""
URL configuration for core project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.views.generic import RedirectView

urlpatterns = [
    path('admin/', admin.site.urls),

    # Default landing redirects to Patient Portal Login (or a public landing page)
    path('', RedirectView.as_view(pattern_name='patient_login', permanent=False)),

    path('accounts/', include('accounts.urls')),
    path('audits/', include('audits.urls')),
    path('billing/', include('billing.urls')),
    path('clinical/', include('clinical.urls')),
    path('documents/', include('documents.urls')),
    path('payments/', include('payments.urls')),
    path('portal/', include('portal.urls')),
]
