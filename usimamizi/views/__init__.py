from .helpers import link_callback, paginate_items
from .auth import ingia, toka, ukurasa_wa_mwanzo
from .students import (
    orodha_wanafunzi,
    sajili_mwanafunzi,
    hariri_mwanafunzi,
    hifadhi_mwanafunzi,
    rudisha_mwanafunzi,
    orodha_walimu,
    orodha_madarasa,
    wanafunzi_darasa,
    mwanafunzi_profile,
    ripoti_watoro,
)
from .attendance import mahudhurio_darasa, chukua_mahudhurio_hifdhu
from .subjects import (
    orodha_masomo,
    somo_detail,
    wanafunzi_hifdhu,
    pakia_nyenzo,
    ongeza_mtihani,
)
from .sabaq import rekodi_sabaq, ripoti_mwanafunzi
from .maendeleo import (
    wanafunzi_maendeleo_mchana,
    rekodi_maendeleo_mchana,
    ripoti_maendeleo_mchana,
)
from .exams import (
    weka_maksi,
    tazama_matokeo,
    pakua_pdf_matokeo,
    mseto_mitihani_darasa,
    ripoti_jumla,
    pakua_pdf_matokeo_jumla,
    pakua_csv_matokeo_jumla,
)
from .academic import ukurasa_mwaka_masomo, hamisha_darasa
from .audit_views import orodha_ukaguzi
from .manage import (
    ongeza_darasa,
    hariri_darasa,
    futa_darasa,
    ongeza_mwalimu,
    hariri_mwalimu,
    orodha_aina_malipo,
    ongeza_aina_malipo,
    hariri_aina_malipo,
    futa_aina_malipo,
)
from .contacts import (
    orodha_mawasiliano,
    mwanafunzi_mawasiliano,
    rekodi_simu_kutoka_profile,
    tuma_whatsapp,
    fungua_whatsapp,
)
from .payments import ukurasa_malipo, weka_malipo, pakua_risiti
from .pdfs import pakua_pdf_mahudhurio, pakua_pdf_sabaq
from .registration import ukurasa_usajili, ongeza_somo
from .edunexus import (
    edunexus_export_walimu_preview,
    edunexus_export_walimu_csv,
    edunexus_export_wanafunzi_preview,
    edunexus_export_wanafunzi_csv,
)

__all__ = [
    "link_callback",
    "paginate_items",
    "ingia",
    "toka",
    "ukurasa_wa_mwanzo",
    "orodha_wanafunzi",
    "sajili_mwanafunzi",
    "hariri_mwanafunzi",
    "hifadhi_mwanafunzi",
    "rudisha_mwanafunzi",
    "orodha_walimu",
    "orodha_madarasa",
    "wanafunzi_darasa",
    "mwanafunzi_profile",
    "ripoti_watoro",
    "mahudhurio_darasa",
    "chukua_mahudhurio_hifdhu",
    "orodha_masomo",
    "somo_detail",
    "wanafunzi_hifdhu",
    "pakia_nyenzo",
    "ongeza_mtihani",
    "rekodi_sabaq",
    "ripoti_mwanafunzi",
    "wanafunzi_maendeleo_mchana",
    "rekodi_maendeleo_mchana",
    "ripoti_maendeleo_mchana",
    "weka_maksi",
    "tazama_matokeo",
    "pakua_pdf_matokeo",
    "mseto_mitihani_darasa",
    "ripoti_jumla",
    "pakua_pdf_matokeo_jumla",
    "pakua_csv_matokeo_jumla",
    "ukurasa_mwaka_masomo",
    "hamisha_darasa",
    "orodha_ukaguzi",
    "ongeza_darasa",
    "hariri_darasa",
    "futa_darasa",
    "ongeza_mwalimu",
    "hariri_mwalimu",
    "orodha_aina_malipo",
    "ongeza_aina_malipo",
    "hariri_aina_malipo",
    "futa_aina_malipo",
    "orodha_mawasiliano",
    "mwanafunzi_mawasiliano",
    "rekodi_simu_kutoka_profile",
    "tuma_whatsapp",
    "fungua_whatsapp",
    "ukurasa_malipo",
    "weka_malipo",
    "pakua_risiti",
    "pakua_pdf_mahudhurio",
    "pakua_pdf_sabaq",
    "ukurasa_usajili",
    "ongeza_somo",
    "edunexus_export_walimu_preview",
    "edunexus_export_walimu_csv",
    "edunexus_export_wanafunzi_preview",
    "edunexus_export_wanafunzi_csv",
]
