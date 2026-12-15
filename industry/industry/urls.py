from django.contrib import admin
from django.urls import path
from django.conf import settings
from django.conf.urls.static import static
from myapp import views

urlpatterns = [

    # Basic / Authentication
    path('admin/', admin.site.urls),
    path('', views.home),
    path('register/', views.register),
    path('login/', views.login_view),
    path('logout/', views.logout_view),

    # Organization
    path('org-home/', views.org_home),
    path('profile/', views.profile),

    # Inspection - Organization
    path('upload-image/', views.upload_image),
    path('inspection-history/', views.inspection_history),
    path('result-detail/<int:result_id>/', views.result_detail),
    path('run-ml-inspection/<int:result_id>/', views.run_ml_inspection),

    # Admin
    path('admin-home/', views.admin_home),
    path('review-inspection/', views.review_inspection),
    path('set-quality-threshold/', views.set_quality_threshold),
    path('admin-organizations/', views.admin_organizations),
    path('admin-inspections/', views.admin_inspections),
    path('admin-inspection-detail/<int:result_id>/', views.admin_inspection_detail),
    path('admin-reports/', views.admin_reports),
    path('admin-delete-org/<int:org_id>/', views.admin_delete_org),

] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)