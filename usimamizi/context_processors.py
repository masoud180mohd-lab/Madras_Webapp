from .permissions import (
    CAP_ATTENDANCE,
    CAP_EXAMS,
    CAP_FEES,
    CAP_MANAGE_STUDENTS,
    CAP_MSETO,
    CAP_PARENT_CONTACT,
    CAP_PROMOTE_CLASS,
    CAP_SABAQ,
    CAP_VIEW_DIRECTORY,
    CAP_VIEW_STUDENTS,
    user_has_capability,
    user_is_admin,
)


def authz_flags(request):
    """Expose capability flags to templates for nav / CTA visibility."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    return {
        "anaweza_ona_wanafunzi": user_has_capability(user, CAP_VIEW_STUDENTS),
        "anaweza_simamia_wanafunzi": user_has_capability(user, CAP_MANAGE_STUDENTS),
        "anaweza_mahudhurio": user_has_capability(user, CAP_ATTENDANCE),
        "anaweza_sabaq": user_has_capability(user, CAP_SABAQ),
        "anaweza_mitihani": user_has_capability(user, CAP_EXAMS),
        "anaweza_mseto": user_has_capability(user, CAP_MSETO),
        "anaweza_malipo": user_has_capability(user, CAP_FEES),
        "anaweza_orodha": user_has_capability(user, CAP_VIEW_DIRECTORY),
        "anaweza_fuata_wazazi": user_has_capability(user, CAP_PARENT_CONTACT),
        "anaweza_hamisha_darasa": user_has_capability(user, CAP_PROMOTE_CLASS),
        "ni_admin_madrasa": user_is_admin(user),
    }


def academic_period(request):
    """Active academic year/term for shell chrome."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    from .academic import get_active_muhula, get_active_mwaka

    muhula_hai = get_active_muhula()
    mwaka_hai = (
        muhula_hai.mwaka
        if (muhula_hai and muhula_hai.mwaka and muhula_hai.mwaka.ni_hai)
        else get_active_mwaka()
    )
    return {
        "mwaka_hai": mwaka_hai,
        "muhula_hai": muhula_hai,
    }
