from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout
from django.contrib import messages
from django.db.models import Avg, Count

from .models import *
from .ml_inference import MODEL_VERSION, predict_defect


def get_current_org(request):
    """Helper to safely retrieve the logged in organization, or None."""
    if not request.user.is_authenticated:
        return None
    return Organization.objects.filter(login=request.user).first()


def _is_admin(user):
    return user.is_authenticated and (user.usertype == "Admin" or user.is_superuser)


def _apply_ml_prediction(result):
    """Run ML inference on a result's product image and persist the prediction."""
    prediction = predict_defect(result.product_image.image.path)
    result.verdict = prediction["verdict"]
    result.confidence_score = prediction["confidence_score"]
    result.model_version = prediction["model_version"]
    result.processing_time_ms = prediction["processing_time_ms"]
    if result.verdict == "Non-Defective":
        result.defect_type = None
    result.save()
    return prediction


def _build_probability_context(result):
    """Return defective and non-defective percentage breakdown from stored verdict/confidence."""
    conf = float(result.confidence_score or 0.0)
    if result.verdict == "Defective" and conf > 0:
        defective_pct = round(conf * 100, 1)
        non_defective_pct = round((1.0 - conf) * 100, 1)
    elif result.verdict == "Non-Defective" and conf > 0:
        non_defective_pct = round(conf * 100, 1)
        defective_pct = round((1.0 - conf) * 100, 1)
    else:
        defective_pct = 0.0
        non_defective_pct = 0.0
    return {
        "defective_pct": defective_pct,
        "non_defective_pct": non_defective_pct,
    }


def home(request):
    features = [
        {"icon": "📷", "title": "Product Image Upload", "desc": "Upload product images directly from the production line for instant inspection."},
        {"icon": "🤖", "title": "Instant ML Detection", "desc": "MobileNetV2 deep learning model scans each image immediately to classify Defective vs Non-Defective."},
        {"icon": "📊", "title": "Quality Analytics", "desc": "Track defect rates, model confidence, thresholds, and inspection history across your production line."},
        {"icon": "🛡️", "title": "Admin Test Audit", "desc": "Administrators can inspect full test details, uploaded imagery, confidence scores, and model telemetry."},
    ]
    return render(request, "home.html", {"features": features})


def org_home(request):
    if not request.user.is_authenticated:
        return redirect("/login/")

    org = get_current_org(request)
    if not org:
        if request.user.usertype == "Admin" or request.user.is_superuser:
            return redirect("/admin-home/")
        messages.error(request, "Organization profile not found.")
        return redirect("/login/")

    all_results = (
        InspectionResult.objects.filter(organization=org)
        .select_related("product_image", "defect_type")
        .order_by("-inspected_date")
    )
    recent_inspections = all_results[:8]
    total_inspected_count = all_results.count()
    defective_count = all_results.filter(verdict="Defective").count()
    non_defective_count = all_results.filter(verdict="Non-Defective").count()
    defect_rate = round((defective_count / total_inspected_count) * 100, 2) if total_inspected_count else 0.0
    pass_rate = round((non_defective_count / total_inspected_count) * 100, 2) if total_inspected_count else 0.0

    avg_conf = all_results.filter(confidence_score__gt=0).aggregate(avg=Avg("confidence_score"))["avg"]
    avg_confidence_pct = round(avg_conf * 100, 1) if avg_conf is not None else 0.0

    avg_ms = all_results.filter(processing_time_ms__isnull=False).aggregate(avg=Avg("processing_time_ms"))["avg"]
    avg_processing_ms = int(round(avg_ms)) if avg_ms is not None else 0

    current_threshold = QualityThreshold.objects.filter(organization=org).order_by("-year").first()
    latest_result = recent_inspections[0] if recent_inspections else None

    context = {
        "org": org,
        "recent_inspections": recent_inspections,
        "latest_result": latest_result,
        "total_inspected": total_inspected_count,
        "defective_count": defective_count,
        "non_defective_count": non_defective_count,
        "defect_rate": defect_rate,
        "pass_rate": pass_rate,
        "avg_confidence_pct": avg_confidence_pct,
        "avg_processing_ms": avg_processing_ms,
        "model_version": MODEL_VERSION,
        "current_threshold": current_threshold,
    }
    return render(request, "ORGANI/home.html", context)


def admin_home(request):
    if not request.user.is_authenticated:
        return redirect("/login/")
    if not _is_admin(request.user):
        messages.error(request, "Admin clearance required.")
        return redirect("/org-home/")

    organizations = Organization.objects.all().order_by("-created_at")
    all_results = (
        InspectionResult.objects.all()
        .select_related("organization", "product_image", "defect_type")
        .order_by("-inspected_date")
    )
    pending_reviews = all_results.filter(verdict="Pending")
    total_inspected_sum = all_results.count()
    total_defective_sum = all_results.filter(verdict="Defective").count()
    total_non_defective_sum = all_results.filter(verdict="Non-Defective").count()
    overall_defect_rate = (
        round((total_defective_sum / total_inspected_sum) * 100, 2) if total_inspected_sum else 0.0
    )

    avg_conf = all_results.filter(confidence_score__gt=0).aggregate(avg=Avg("confidence_score"))["avg"]
    avg_confidence_pct = round(avg_conf * 100, 1) if avg_conf is not None else 0.0

    avg_ms = all_results.filter(processing_time_ms__isnull=False).aggregate(avg=Avg("processing_time_ms"))["avg"]
    avg_processing_ms = int(round(avg_ms)) if avg_ms is not None else 0

    context = {
        "organizations": organizations,
        "pending_reviews": pending_reviews,
        "recent_results": all_results[:10],
        "total_inspected_sum": total_inspected_sum,
        "total_defective_sum": total_defective_sum,
        "total_non_defective_sum": total_non_defective_sum,
        "overall_defect_rate": overall_defect_rate,
        "avg_confidence_pct": avg_confidence_pct,
        "avg_processing_ms": avg_processing_ms,
        "model_version": MODEL_VERSION,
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
            viewpassword=password,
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
# INSPECTION MODULE (AUTOMATED ML DETECTION)
# ---------------------------------------------------------------------

def upload_image(request):
    """
    Org uploads a product image, runs the trained ML defect detection model
    immediately, persists the result, and redirects straight to result detail.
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
            return render(request, "ORGANI/upload_image.html", {"org": org, "model_version": MODEL_VERSION})

        product_image = ProductImage.objects.create(
            organization=org,
            image=image_file,
            product_name=product_name,
            batch_id=batch_id,
        )

        try:
            prediction = predict_defect(product_image.image.path)
        except Exception as exc:
            # Clean up invalid upload if image couldn't be processed
            product_image.image.delete(save=False)
            product_image.delete()
            messages.error(request, f"Could not analyze uploaded image: {exc}")
            return render(request, "ORGANI/upload_image.html", {"org": org, "model_version": MODEL_VERSION})

        result = InspectionResult.objects.create(
            product_image=product_image,
            organization=org,
            verdict=prediction["verdict"],
            confidence_score=prediction["confidence_score"],
            model_version=prediction["model_version"],
            processing_time_ms=prediction["processing_time_ms"],
        )

        messages.success(
            request,
            f"ML Inspection #{result.id} complete: {result.verdict} ({result.confidence_percent}% confidence).",
        )
        return redirect(f"/result-detail/{result.id}/")

    return render(request, "ORGANI/upload_image.html", {"org": org, "model_version": MODEL_VERSION})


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
    avg_conf = results.filter(confidence_score__gt=0).aggregate(avg=Avg("confidence_score"))["avg"]
    avg_confidence_pct = round(avg_conf * 100, 1) if avg_conf is not None else 0.0

    context = {
        "org": org,
        "results": results,
        "total_inspected": total_inspected,
        "defective_count": defective_count,
        "non_defective_count": non_defective_count,
        "pending_count": pending_count,
        "avg_confidence_pct": avg_confidence_pct,
    }
    return render(request, "ORGANI/inspection_history.html", context)


def result_detail(request, result_id):
    if not request.user.is_authenticated:
        return redirect("/login/")
    org = get_current_org(request)
    if not org:
        return redirect("/login/")

    result = get_object_or_404(
        InspectionResult.objects.select_related("product_image", "defect_type", "organization"),
        id=result_id,
        organization=org,
    )
    context = {"org": org, "result": result, **_build_probability_context(result)}
    return render(request, "ORGANI/result_detail.html", context)


def run_ml_inspection(request, result_id):
    """Run or re-run ML defect detection on an existing inspection record."""
    if not request.user.is_authenticated:
        return redirect("/login/")

    if _is_admin(request.user):
        result = get_object_or_404(InspectionResult.objects.select_related("product_image"), id=result_id)
        fallback_url = f"/admin-inspection-detail/{result.id}/"
    else:
        org = get_current_org(request)
        if not org:
            return redirect("/login/")
        result = get_object_or_404(
            InspectionResult.objects.select_related("product_image"),
            id=result_id,
            organization=org,
        )
        fallback_url = f"/result-detail/{result.id}/"

    if request.method == "POST":
        try:
            _apply_ml_prediction(result)
            messages.success(
                request,
                f"ML Inspection #{result.id} updated: {result.verdict} ({result.confidence_percent}% confidence).",
            )
        except Exception as exc:
            messages.error(request, f"ML analysis failed for Inspection #{result.id}: {exc}")

    return redirect(request.META.get("HTTP_REFERER", fallback_url))


# ---------------------------------------------------------------------
# ADMIN MODULE (TEST DETAILS, RESULTS & ANALYTICS)
# ---------------------------------------------------------------------

def review_inspection(request):
    """
    Allows admin to optionally tag defect type or override verdict on an existing record.
    """
    if not _is_admin(request.user):
        messages.error(request, "Admin access required.")
        return redirect("/login/")

    if request.method == "POST":
        result_id = request.POST.get("result_id")
        action = request.POST.get("action")
        defect_type_id = request.POST.get("defect_type_id")

        result = get_object_or_404(InspectionResult, id=result_id)

        if action == "mark_defective":
            result.verdict = "Defective"
            result.defect_type_id = defect_type_id or None
        elif action == "mark_non_defective":
            result.verdict = "Non-Defective"
            result.defect_type = None
        elif action == "update_defect_type":
            result.defect_type_id = defect_type_id or None

        result.save()

        messages.success(
            request,
            f"Inspection #{result.id} for '{result.organization.organization_name}' updated ({result.verdict}).",
        )
        return redirect(request.META.get("HTTP_REFERER", f"/admin-inspection-detail/{result.id}/"))

    return redirect("/admin-inspections/")


def set_quality_threshold(request):
    if not _is_admin(request.user):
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
        return redirect(request.META.get("HTTP_REFERER", "/admin-home/"))

    return redirect("/admin-home/")


def admin_organizations(request):
    if not _is_admin(request.user):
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
    if not _is_admin(request.user):
        return redirect("/login/")

    all_results = (
        InspectionResult.objects.all()
        .select_related("organization", "product_image", "defect_type")
        .order_by("-inspected_date")
    )
    verdict_filter = request.GET.get("verdict", "All").strip()
    org_filter = request.GET.get("org", "").strip()

    filtered_results = all_results
    if verdict_filter in ("Defective", "Non-Defective", "Pending"):
        filtered_results = filtered_results.filter(verdict=verdict_filter)
    else:
        verdict_filter = "All"

    if org_filter.isdigit():
        filtered_results = filtered_results.filter(organization_id=int(org_filter))
        org_filter = int(org_filter)
    else:
        org_filter = ""

    organizations = Organization.objects.all()
    defect_types = DefectType.objects.all()
    defective_results = all_results.filter(verdict="Defective")
    non_defective_results = all_results.filter(verdict="Non-Defective")
    pending_results = all_results.filter(verdict="Pending")
    avg_conf = all_results.filter(confidence_score__gt=0).aggregate(avg=Avg("confidence_score"))["avg"]
    avg_confidence_pct = round(avg_conf * 100, 1) if avg_conf is not None else 0.0

    context = {
        "results": filtered_results,
        "all_count": all_results.count(),
        "organizations": organizations,
        "defect_types": defect_types,
        "defective_results": defective_results,
        "non_defective_results": non_defective_results,
        "pending_results": pending_results,
        "avg_confidence_pct": avg_confidence_pct,
        "selected_verdict": verdict_filter,
        "selected_org": org_filter,
    }
    return render(request, "ADMIN/inspections.html", context)


def admin_inspection_detail(request, result_id):
    if not _is_admin(request.user):
        messages.error(request, "Admin access required.")
        return redirect("/login/")

    result = get_object_or_404(
        InspectionResult.objects.select_related("organization", "product_image", "defect_type"),
        id=result_id,
    )
    defect_types = DefectType.objects.all()
    context = {
        "result": result,
        "defect_types": defect_types,
        **_build_probability_context(result),
    }
    return render(request, "ADMIN/inspection_detail.html", context)


def admin_reports(request):
    if not _is_admin(request.user):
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
    if not _is_admin(request.user):
        return redirect("/login/")

    org = get_object_or_404(Organization, id=org_id)
    org_name = org.organization_name
    login_user = org.login
    org.delete()
    if login_user:
        login_user.delete()

    messages.success(request, f"Organization '{org_name}' and associated credentials deleted.")
    return redirect("/admin-organizations/")
