from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout
from django.contrib import messages
from django.db.models import Avg, Count

from .models import *


def get_current_org(request):
    """Helper to safely retrieve the logged in organization, or None."""
    if not request.user.is_authenticated:
        return None
    return Organization.objects.filter(login=request.user).first()


def home(request):
    features = [
        {"icon": "📷", "title": "Product Image Upload", "desc": "Submit product images for inspection directly from the production line."},
        {"icon": "🧑‍🔬", "title": "Expert Review", "desc": "Quality inspectors examine each submission and record a defective or defect-free verdict."},
        {"icon": "📊", "title": "Quality Analytics", "desc": "Track defect rates, thresholds, and inspection history across your production line."},
        {"icon": "🛡️", "title": "Auditable Records", "desc": "Every inspection is logged with reviewer, verdict, and timestamp for compliance."},
    ]
    return render(request, "home.html", {"features": features})


def org_home(request):
    if not request.user.is_authenticated:
        return redirect("/login/")

    org = get_current_org(request)
    if not org:
        if request.user.usertype == "Admin":
            return redirect("/admin-home/")
        messages.error(request, "Organization profile not found.")
        return redirect("/login/")

    recent_inspections = (
        InspectionResult.objects.filter(organization=org)
        .select_related("product_image", "defect_type")
        .order_by("-inspected_date")[:5]
    )
    total_inspected_count = InspectionResult.objects.filter(organization=org).count()
    defective_count = InspectionResult.objects.filter(organization=org, verdict="Defective").count()
    defect_rate = round((defective_count / total_inspected_count) * 100, 2) if total_inspected_count else 0.0

    current_threshold = QualityThreshold.objects.filter(organization=org).order_by("-year").first()

    context = {
        "org": org,
        "recent_inspections": recent_inspections,
        "total_inspected": total_inspected_count,
        "defective_count": defective_count,
        "defect_rate": defect_rate,
        "current_threshold": current_threshold,
    }
    return render(request, "ORGANI/home.html", context)


def admin_home(request):
    if not request.user.is_authenticated:
        return redirect("/login/")
    if request.user.usertype != "Admin" and not request.user.is_superuser:
        messages.error(request, "Admin clearance required.")
        return redirect("/org-home/")

    organizations = Organization.objects.all().order_by("-created_at")
    pending_reviews = InspectionResult.objects.filter(verdict="Pending").order_by("-inspected_date")
    all_results = InspectionResult.objects.all()
    total_inspected_sum = all_results.count()
    total_defective_sum = all_results.filter(verdict="Defective").count()

    context = {
        "organizations": organizations,
        "pending_reviews": pending_reviews,
        "total_inspected_sum": total_inspected_sum,
        "total_defective_sum": total_defective_sum,
        "total_orgs_count": organizations.count(),
        "pending_count": pending_reviews.count(),
    }
    return render(request, "ADMIN/home.html", context)


def register(request):
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "").strip()
        organization_name = request.POST.get("organization_name", "").strip()
        email = request.POST.get("email", "").strip()
        phone = request.POST.get("phone", "").strip()
        address = request.POST.get("address", "").strip()
        industry_type = request.POST.get("industry_type", "").strip()

        if Login.objects.filter(username=username).exists():
            messages.error(request, "Username already exists. Please choose a different handle.")
            return render(request, "register.html")

        user = Login.objects.create_user(
            username=username,
            password=password,
            usertype="Organization",
        )

        Organization.objects.create(
            login=user,
            organization_name=organization_name,
            email=email,
            phone=phone,
            address=address,
            industry_type=industry_type,
        )

        messages.success(request, "Organization registered successfully. Please log in to start submitting inspections.")
        return redirect("/login/")

    return render(request, "register.html")


def login_view(request):
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "").strip()
        user = authenticate(request, username=username, password=password)

        if user is not None:
            auth_login(request, user)
            messages.success(request, f"Welcome back, {user.username}!")
            if user.usertype == "Admin" or user.is_superuser:
                return redirect("/admin-home/")
            return redirect("/org-home/")

        messages.error(request, "Invalid username or password credentials.")
        return render(request, "login.html")

    return render(request, "login.html")


def logout_view(request):
    auth_logout(request)
    messages.info(request, "You have been securely logged out.")
    return redirect("/login/")


# ---------------------------------------------------------------------
# ORGANIZATION PROFILE
# ---------------------------------------------------------------------

def profile(request):
    if not request.user.is_authenticated:
        return redirect("/login/")
    org = get_current_org(request)
    if not org:
        return redirect("/login/")

    if request.method == "POST":
        org.organization_name = request.POST.get("organization_name", org.organization_name)
        org.email = request.POST.get("email", org.email)
        org.phone = request.POST.get("phone", org.phone)
        org.address = request.POST.get("address", org.address)
        org.industry_type = request.POST.get("industry_type", org.industry_type)
        org.save()
        messages.success(request, "Organization profile successfully updated.")
        return redirect("/profile/")

    total_inspections = InspectionResult.objects.filter(organization=org).count()
    return render(request, "ORGANI/profile.html", {"org": org, "total_inspections": total_inspections})


# ---------------------------------------------------------------------
# INSPECTION MODULE
# ---------------------------------------------------------------------

def upload_image(request):
    """
    Org submits a product image. No automatic classification here —
    the result starts as "Pending" and waits for an admin/inspector
    to review it in the ADMIN MODULE below.
    """
    if not request.user.is_authenticated:
        return redirect("/login/")
    org = get_current_org(request)
    if not org:
        return redirect("/login/")

    if request.method == "POST":
        image_file = request.FILES.get("image")
        product_name = request.POST.get("product_name", "").strip()
        batch_id = request.POST.get("batch_id", "").strip()

        if not image_file:
            messages.error(request, "Please select a product image to upload.")
            return render(request, "ORGANI/upload_image.html", {"org": org})

        product_image = ProductImage.objects.create(
            organization=org,
            image=image_file,
            product_name=product_name,
            batch_id=batch_id,
        )

        result = InspectionResult.objects.create(
            product_image=product_image,
            organization=org,
            verdict="Pending",
            confidence_score=0,
        )

        messages.success(request, f"Inspection #{result.id} submitted and awaiting review.")
        return redirect("/inspection-history/")

    return render(request, "ORGANI/upload_image.html", {"org": org})


def inspection_history(request):
    if not request.user.is_authenticated:
        return redirect("/login/")
    org = get_current_org(request)
    if not org:
        return redirect("/login/")

    results = (
        InspectionResult.objects.filter(organization=org)
        .select_related("product_image", "defect_type")
        .order_by("-inspected_date")
    )
    total_inspected = results.count()
    defective_count = results.filter(verdict="Defective").count()
    non_defective_count = results.filter(verdict="Non-Defective").count()
    pending_count = results.filter(verdict="Pending").count()

    context = {
        "org": org,
        "results": results,
        "total_inspected": total_inspected,
        "defective_count": defective_count,
        "non_defective_count": non_defective_count,
        "pending_count": pending_count,
    }
    return render(request, "ORGANI/inspection_history.html", context)


def result_detail(request, result_id):
    if not request.user.is_authenticated:
        return redirect("/login/")
    org = get_current_org(request)
    if not org:
        return redirect("/login/")

    result = get_object_or_404(InspectionResult, id=result_id, organization=org)
    return render(request, "ORGANI/result_detail.html", {"org": org, "result": result})


# ---------------------------------------------------------------------
# ADMIN MODULE
# ---------------------------------------------------------------------

def review_inspection(request):
    """
    Admin/inspector manually examines a submitted image and records
    the verdict, optionally tagging a specific defect type.
    """
    if not request.user.is_authenticated or (request.user.usertype != "Admin" and not request.user.is_superuser):
        messages.error(request, "Admin access required.")
        return redirect("/login/")

    if request.method == "POST":
        result_id = request.POST.get("result_id")
        action = request.POST.get("action")  # "mark_defective" / "mark_non_defective"
        defect_type_id = request.POST.get("defect_type_id")

        result = get_object_or_404(InspectionResult, id=result_id)

        if action == "mark_defective":
            result.verdict = "Defective"
            result.defect_type_id = defect_type_id or None
        elif action == "mark_non_defective":
            result.verdict = "Non-Defective"
            result.defect_type = None

        result.save()

        messages.success(
            request,
            f"Inspection #{result.id} for '{result.organization.organization_name}' reviewed as {result.verdict}.",
        )
        return redirect(request.META.get('HTTP_REFERER', '/admin-home/'))

    return redirect("/admin-home/")


def set_quality_threshold(request):
    if not request.user.is_authenticated or (request.user.usertype != "Admin" and not request.user.is_superuser):
        messages.error(request, "Admin access required.")
        return redirect("/login/")

    if request.method == "POST":
        org_id = request.POST.get("org_id")
        try:
            year = int(request.POST.get("year", 2026))
            max_rate = float(request.POST.get("max_defect_rate", 0))
        except ValueError:
            messages.error(request, "Please enter valid numeric values for year and defect rate.")
            return redirect("/admin-home/")

        org = get_object_or_404(Organization, id=org_id)

        threshold_obj, created = QualityThreshold.objects.get_or_create(
            organization=org, year=year, defaults={"max_defect_rate": max_rate}
        )
        if not created:
            threshold_obj.max_defect_rate = max_rate
            threshold_obj.save()

        messages.success(
            request,
            f"Quality threshold of {max_rate}% for Year {year} configured for '{org.organization_name}'.",
        )
        return redirect(request.META.get('HTTP_REFERER', '/admin-home/'))

    return redirect("/admin-home/")


def admin_organizations(request):
    if not request.user.is_authenticated or (request.user.usertype != "Admin" and not request.user.is_superuser):
        return redirect("/login/")

    organizations = Organization.objects.all().order_by("-created_at")
    org_data = []
    for org in organizations:
        inspected_count = InspectionResult.objects.filter(organization=org).count()
        defective_count = InspectionResult.objects.filter(organization=org, verdict="Defective").count()
        defect_rate = round((defective_count / inspected_count) * 100, 2) if inspected_count else 0.0
        threshold_obj = QualityThreshold.objects.filter(organization=org).order_by("-year").first()
        org_data.append({
            "org": org,
            "inspected_count": inspected_count,
            "defective_count": defective_count,
            "defect_rate": defect_rate,
            "threshold": threshold_obj.max_defect_rate if threshold_obj else None,
            "threshold_year": threshold_obj.year if threshold_obj else None,
        })

    return render(request, "ADMIN/organizations.html", {"org_data": org_data, "total_count": organizations.count()})


def admin_inspections(request):
    if not request.user.is_authenticated or (request.user.usertype != "Admin" and not request.user.is_superuser):
        return redirect("/login/")

    results = InspectionResult.objects.all().select_related("organization", "defect_type").order_by("-inspected_date")
    organizations = Organization.objects.all()
    defect_types = DefectType.objects.all()
    defective_results = results.filter(verdict="Defective")
    non_defective_results = results.filter(verdict="Non-Defective")
    pending_results = results.filter(verdict="Pending")

    context = {
        "results": results,
        "organizations": organizations,
        "defect_types": defect_types,
        "defective_results": defective_results,
        "non_defective_results": non_defective_results,
        "pending_results": pending_results,
    }
    return render(request, "ADMIN/inspections.html", context)


def admin_reports(request):
    if not request.user.is_authenticated or (request.user.usertype != "Admin" and not request.user.is_superuser):
        return redirect("/login/")

    total_orgs = Organization.objects.count()
    all_results = InspectionResult.objects.all()
    total_inspected = all_results.count()
    total_defective = all_results.filter(verdict="Defective").count()
    overall_defect_rate = round((total_defective / total_inspected) * 100, 2) if total_inspected else 0.0

    # Defect type breakdown
    defect_type_stats = (
        all_results.filter(verdict="Defective", defect_type__isnull=False)
        .values("defect_type__name")
        .annotate(count=Count("id"))
        .order_by("-count")
    )

    # Sector breakdown
    industry_stats = (
        Organization.objects.values("industry_type")
        .annotate(count=Count("id"))
        .order_by("-count")
    )

    context = {
        "total_orgs": total_orgs,
        "total_inspected": total_inspected,
        "total_defective": total_defective,
        "overall_defect_rate": overall_defect_rate,
        "defect_type_stats": defect_type_stats,
        "industry_stats": industry_stats,
    }
    return render(request, "ADMIN/reports.html", context)


def admin_delete_org(request, org_id):
    if not request.user.is_authenticated or (request.user.usertype != "Admin" and not request.user.is_superuser):
        return redirect("/login/")

    org = get_object_or_404(Organization, id=org_id)
    org_name = org.organization_name
    login_user = org.login
    org.delete()
    if login_user:
        login_user.delete()

    messages.success(request, f"Organization '{org_name}' and associated credentials deleted.")
    return redirect("/admin-organizations/")