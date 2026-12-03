from django.urls import path
from django.views.generic import RedirectView

app_name = 'monitoring'

urlpatterns = [
    path('', RedirectView.as_view(pattern_name='admin:monitoring_querylog_changelist'), name='dashboard'),
]
