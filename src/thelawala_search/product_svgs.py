"""Bespoke product-type SVG illustrations for all 50 base catalog products."""

from __future__ import annotations

import html
import re
from pathlib import Path

from thelawala_search.data_loader import normalize_text

# (slug, primary_fg, bg_tint, label, svg_artwork)
_PRODUCT_SPECS: dict[str, tuple[str, str, str, str]] = {
    # Fruits & Vegetables
    "tomato": (
        "#dc2626", "#fee2e2", "Tomato",
        '<circle cx="60" cy="60" r="24" fill="#ef4444" stroke="#b91c1c" stroke-width="2"/>'
        '<ellipse cx="52" cy="52" rx="6" ry="4" transform="rotate(-25 52 52)" fill="#fca5a5" opacity="0.65"/>'
        '<path d="M60 36 C55 28 47 31 48 36 C53 35 57 36 60 36 Z" fill="#16a34a"/>'
        '<path d="M60 36 C65 28 73 31 72 36 C67 35 63 36 60 36 Z" fill="#16a34a"/>'
        '<path d="M60 36 V26" stroke="#15803d" stroke-width="3" stroke-linecap="round"/>',
    ),
    "onion": (
        "#9333ea", "#f3e8ff", "Onion",
        '<path d="M60 28 C44 42 36 56 40 72 C44 82 52 86 60 86 C68 86 76 82 80 72 C84 56 76 42 60 28 Z" fill="#c084fc" stroke="#7e22ce" stroke-width="2"/>'
        '<path d="M60 30 C52 46 50 66 56 84 M60 30 C68 46 70 66 64 84" fill="none" stroke="#9333ea" stroke-width="1.5" opacity="0.6"/>'
        '<path d="M57 28 L60 18 L63 28" fill="none" stroke="#16a34a" stroke-width="2.5" stroke-linecap="round"/>',
    ),
    "potato": (
        "#a16207", "#fef3c7", "Potato",
        '<ellipse cx="60" cy="60" rx="28" ry="20" transform="rotate(-12 60 60)" fill="#eab308" opacity="0.55" stroke="#a16207" stroke-width="2.2"/>'
        '<circle cx="48" cy="55" r="2" fill="#854d0e" opacity="0.65"/>'
        '<circle cx="67" cy="63" r="2.2" fill="#854d0e" opacity="0.65"/>'
        '<circle cx="58" cy="66" r="1.5" fill="#854d0e" opacity="0.65"/>',
    ),
    "brinjal": (
        "#6b21a8", "#f3e8ff", "Brinjal",
        '<path d="M54 32 C42 42 38 64 46 78 C52 86 68 86 74 76 C80 64 74 42 66 32 Z" fill="#7e22ce" stroke="#581c87" stroke-width="2"/>'
        '<path d="M50 35 Q60 26 70 35 L64 41 L60 37 L56 41 Z" fill="#16a34a"/>'
        '<path d="M60 31 V22" stroke="#15803d" stroke-width="3" stroke-linecap="round"/>',
    ),
    "bottle_gourd": (
        "#15803d", "#dcfce7", "Bottle Gourd",
        '<path d="M56 26 C52 34 52 42 48 52 C42 66 46 84 60 84 C74 84 78 66 72 52 C68 42 68 34 64 26 Z" fill="#4ade80" opacity="0.7" stroke="#15803d" stroke-width="2.2"/>'
        '<path d="M60 26 V19" stroke="#166534" stroke-width="3" stroke-linecap="round"/>',
    ),
    "drumstick": (
        "#15803d", "#dcfce7", "Drumstick",
        '<line x1="36" y1="80" x2="78" y2="26" stroke="#16a34a" stroke-width="6" stroke-linecap="round"/>'
        '<line x1="46" y1="84" x2="84" y2="34" stroke="#22c55e" stroke-width="5" stroke-linecap="round"/>'
        '<line x1="36" y1="80" x2="78" y2="26" stroke="#15803d" stroke-width="1.5" stroke-dasharray="4 6"/>',
    ),
    "banana": (
        "#ca8a04", "#fef9c3", "Banana",
        '<path d="M36 68 Q56 84 82 54 Q70 64 46 56 Z" fill="#facc15" stroke="#a16207" stroke-width="2" stroke-linejoin="round"/>'
        '<path d="M42 58 Q62 72 84 42 Q72 54 50 46 Z" fill="#fde047" stroke="#a16207" stroke-width="2" stroke-linejoin="round"/>'
        '<path d="M80 42 L85 36" stroke="#713f12" stroke-width="3" stroke-linecap="round"/>',
    ),
    "apple": (
        "#dc2626", "#fee2e2", "Apple",
        '<path d="M60 36 C44 32 34 48 38 66 C41 80 51 86 60 82 C69 86 79 80 82 66 C86 48 76 32 60 36 Z" fill="#ef4444" stroke="#991b1b" stroke-width="2"/>'
        '<path d="M60 36 C60 26 68 20 74 22 C72 29 66 34 60 36 Z" fill="#22c55e"/>'
        '<path d="M60 36 V26" stroke="#78350f" stroke-width="2.5" stroke-linecap="round"/>',
    ),
    # Dairy
    "milk": (
        "#0f766e", "#ccfbf1", "Fresh Milk",
        '<rect x="44" y="30" width="32" height="54" rx="4" fill="#ffffff" stroke="#0f766e" stroke-width="2.4"/>'
        '<path d="M44 30 L52 18 H68 L76 30" fill="#ccfbf1" stroke="#0f766e" stroke-width="2.4" stroke-linejoin="round"/>'
        '<rect x="44" y="50" width="32" height="16" fill="#0d9488" opacity="0.25"/>'
        '<path d="M60 51 C56 57 55 61 55 63 A5 5 0 0 0 65 63 C65 61 64 57 60 51 Z" fill="#0f766e"/>',
    ),
    "full_cream_milk": (
        "#b45309", "#fef3c7", "Full Cream",
        '<rect x="44" y="30" width="32" height="54" rx="4" fill="#fffbeb" stroke="#b45309" stroke-width="2.4"/>'
        '<path d="M44 30 L52 18 H68 L76 30" fill="#fde68a" stroke="#b45309" stroke-width="2.4" stroke-linejoin="round"/>'
        '<circle cx="60" cy="58" r="9" fill="#f59e0b" opacity="0.35" stroke="#b45309" stroke-width="1.8"/>',
    ),
    "toned_milk": (
        "#0369a1", "#e0f2fe", "Toned Milk",
        '<rect x="44" y="30" width="32" height="54" rx="4" fill="#f0f9ff" stroke="#0369a1" stroke-width="2.4"/>'
        '<path d="M44 30 L52 18 H68 L76 30" fill="#bae6fd" stroke="#0369a1" stroke-width="2.4" stroke-linejoin="round"/>'
        '<path d="M44 56 Q60 50 76 56 V84 H44 Z" fill="#0284c7" opacity="0.25"/>',
    ),
    "buffalo_milk": (
        "#1e40af", "#dbeafe", "Buffalo Milk",
        '<rect x="44" y="30" width="32" height="54" rx="4" fill="#eff6ff" stroke="#1e40af" stroke-width="2.4"/>'
        '<path d="M44 30 L52 18 H68 L76 30" fill="#bfdbfe" stroke="#1e40af" stroke-width="2.4" stroke-linejoin="round"/>'
        '<rect x="48" y="48" width="24" height="20" rx="3" fill="#1d4ed8" opacity="0.22"/>',
    ),
    "chocolate_milk": (
        "#78350f", "#fef3c7", "Choco Milk",
        '<rect x="46" y="32" width="28" height="52" rx="6" fill="#92400e" opacity="0.85" stroke="#451a03" stroke-width="2"/>'
        '<rect x="52" y="22" width="16" height="10" rx="2" fill="#451a03"/>'
        '<rect x="46" y="48" width="28" height="16" fill="#fde68a" opacity="0.85"/>',
    ),
    "flavoured_milk": (
        "#db2777", "#fce7f3", "Flavoured Milk",
        '<rect x="46" y="32" width="28" height="52" rx="8" fill="#f472b6" opacity="0.65" stroke="#be185d" stroke-width="2"/>'
        '<rect x="52" y="22" width="16" height="10" rx="2" fill="#be185d"/>'
        '<circle cx="60" cy="58" r="7" fill="#ffffff" opacity="0.85"/>',
    ),
    "milk_powder": (
        "#0f766e", "#e0f2fe", "Milk Powder",
        '<rect x="38" y="32" width="44" height="50" rx="5" fill="#ffffff" stroke="#0f766e" stroke-width="2.4"/>'
        '<rect x="36" y="26" width="48" height="8" rx="3" fill="#0d9488"/>'
        '<circle cx="60" cy="57" r="10" fill="#ccfbf1" stroke="#0f766e" stroke-width="1.8"/>',
    ),
    "curd": (
        "#0f766e", "#ccfbf1", "Fresh Curd",
        '<path d="M36 42 H84 L78 78 A6 6 0 0 1 72 83 H48 A6 6 0 0 1 42 78 Z" fill="#ffffff" stroke="#0f766e" stroke-width="2.4"/>'
        '<rect x="33" y="34" width="54" height="8" rx="4" fill="#14b8a6" stroke="#0f766e" stroke-width="2"/>'
        '<path d="M46 58 Q60 52 74 58" fill="none" stroke="#0f766e" stroke-width="2"/>',
    ),
    "paneer": (
        "#0f766e", "#f0fdfa", "Paneer",
        '<rect x="36" y="46" width="26" height="26" rx="4" fill="#ffffff" stroke="#0f766e" stroke-width="2.2"/>'
        '<rect x="56" y="36" width="26" height="26" rx="4" fill="#f8fafc" stroke="#0f766e" stroke-width="2.2"/>'
        '<rect x="48" y="54" width="26" height="26" rx="4" fill="#ffffff" stroke="#0d9488" stroke-width="2.2"/>',
    ),
    "butter": (
        "#d97706", "#fef3c7", "Butter",
        '<polygon points="34,64 52,44 86,44 68,64" fill="#fde047" stroke="#b45309" stroke-width="2" stroke-linejoin="round"/>'
        '<polygon points="34,64 68,64 68,78 34,78" fill="#facc15" stroke="#b45309" stroke-width="2" stroke-linejoin="round"/>'
        '<polygon points="68,64 86,44 86,58 68,78" fill="#eab308" stroke="#b45309" stroke-width="2" stroke-linejoin="round"/>',
    ),
    # Staples
    "basmati_rice": (
        "#0f766e", "#fef3c7", "Basmati Rice",
        '<rect x="38" y="28" width="44" height="56" rx="6" fill="#fffbeb" stroke="#b45309" stroke-width="2.2"/>'
        '<rect x="38" y="42" width="44" height="18" fill="#0f766e" opacity="0.85"/>'
        '<ellipse cx="52" cy="70" rx="3" ry="6" transform="rotate(-20 52 70)" fill="#d97706"/>'
        '<ellipse cx="64" cy="70" rx="3" ry="6" transform="rotate(20 64 70)" fill="#d97706"/>',
    ),
    "sona_masoori_rice": (
        "#b45309", "#fef3c7", "Sona Masoori",
        '<rect x="38" y="28" width="44" height="56" rx="6" fill="#ffffff" stroke="#b45309" stroke-width="2.2"/>'
        '<rect x="38" y="42" width="44" height="18" fill="#d97706" opacity="0.8"/>'
        '<circle cx="52" cy="71" r="3" fill="#b45309"/><circle cx="60" cy="71" r="3" fill="#b45309"/><circle cx="68" cy="71" r="3" fill="#b45309"/>',
    ),
    "raw_rice": (
        "#475569", "#f1f5f9", "Raw Rice",
        '<rect x="38" y="28" width="44" height="56" rx="6" fill="#ffffff" stroke="#475569" stroke-width="2.2"/>'
        '<path d="M38 60 Q60 50 82 60 V78 A6 6 0 0 1 76 84 H44 A6 6 0 0 1 38 78 Z" fill="#e2e8f0"/>',
    ),
    "brown_rice": (
        "#78350f", "#ffedd5", "Brown Rice",
        '<rect x="38" y="28" width="44" height="56" rx="6" fill="#fed7aa" stroke="#78350f" stroke-width="2.2"/>'
        '<rect x="38" y="44" width="44" height="16" fill="#9a3412" opacity="0.85"/>',
    ),
    "wheat_atta": (
        "#b45309", "#fef3c7", "Wheat Atta",
        '<rect x="36" y="28" width="48" height="56" rx="6" fill="#fef3c7" stroke="#92400e" stroke-width="2.2"/>'
        '<path d="M60 38 V72 M60 44 L52 38 M60 52 L52 46 M60 44 L68 38 M60 52 L68 46" stroke="#b45309" stroke-width="2.4" stroke-linecap="round"/>',
    ),
    "multigrain_atta": (
        "#15803d", "#dcfce7", "Multigrain",
        '<rect x="36" y="28" width="48" height="56" rx="6" fill="#ecfdf5" stroke="#15803d" stroke-width="2.2"/>'
        '<circle cx="52" cy="52" r="5" fill="#16a34a" opacity="0.7"/>'
        '<circle cx="68" cy="52" r="5" fill="#d97706" opacity="0.7"/>'
        '<circle cx="60" cy="64" r="5" fill="#b45309" opacity="0.7"/>',
    ),
    "maida": (
        "#0369a1", "#e0f2fe", "Maida Flour",
        '<rect x="38" y="28" width="44" height="56" rx="6" fill="#ffffff" stroke="#0369a1" stroke-width="2.2"/>'
        '<path d="M46 56 Q60 42 74 56 Z" fill="#bae6fd" stroke="#0284c7" stroke-width="1.8"/>',
    ),
    # Pulses
    "toor_dal": (
        "#ca8a04", "#fef9c3", "Toor Dal",
        '<path d="M32 54 H88 C86 74 74 84 60 84 C46 84 34 74 32 54 Z" fill="#fef08a" stroke="#a16207" stroke-width="2.2"/>'
        '<ellipse cx="50" cy="48" rx="6" ry="4" fill="#facc15" stroke="#a16207" stroke-width="1.5"/>'
        '<ellipse cx="62" cy="45" rx="6" ry="4" fill="#eab308" stroke="#a16207" stroke-width="1.5"/>'
        '<ellipse cx="72" cy="49" rx="6" ry="4" fill="#facc15" stroke="#a16207" stroke-width="1.5"/>',
    ),
    "moong_dal": (
        "#65a30d", "#ecfccb", "Moong Dal",
        '<path d="M32 54 H88 C86 74 74 84 60 84 C46 84 34 74 32 54 Z" fill="#d9f99d" stroke="#4d7c0f" stroke-width="2.2"/>'
        '<circle cx="49" cy="48" r="4.5" fill="#84cc16"/><circle cx="60" cy="45" r="4.5" fill="#eab308"/><circle cx="71" cy="48" r="4.5" fill="#84cc16"/>',
    ),
    "masoor_dal": (
        "#ea580c", "#ffedd5", "Masoor Dal",
        '<path d="M32 54 H88 C86 74 74 84 60 84 C46 84 34 74 32 54 Z" fill="#fdba74" stroke="#c2410c" stroke-width="2.2"/>'
        '<circle cx="50" cy="48" r="4.5" fill="#f97316"/><circle cx="60" cy="45" r="4.5" fill="#ea580c"/><circle cx="70" cy="48" r="4.5" fill="#f97316"/>',
    ),
    "chana_dal": (
        "#b45309", "#fef3c7", "Chana Dal",
        '<path d="M32 54 H88 C86 74 74 84 60 84 C46 84 34 74 32 54 Z" fill="#fde68a" stroke="#b45309" stroke-width="2.2"/>'
        '<circle cx="50" cy="48" r="5" fill="#f59e0b"/><circle cx="61" cy="44" r="5" fill="#d97706"/><circle cx="71" cy="48" r="5" fill="#f59e0b"/>',
    ),
    "urad_dal": (
        "#334155", "#f1f5f9", "Urad Dal",
        '<path d="M32 54 H88 C86 74 74 84 60 84 C46 84 34 74 32 54 Z" fill="#cbd5e1" stroke="#334155" stroke-width="2.2"/>'
        '<circle cx="50" cy="48" r="4.5" fill="#475569"/><circle cx="60" cy="45" r="4.5" fill="#1e293b"/><circle cx="70" cy="48" r="4.5" fill="#475569"/>',
    ),
    # Edible Oils
    "sunflower_oil": (
        "#ca8a04", "#fef9c3", "Sunflower Oil",
        '<path d="M53 20 H67 V28 L76 40 V80 A5 5 0 0 1 71 85 H49 A5 5 0 0 1 44 80 V40 L53 28 Z" fill="#fef08a" stroke="#a16207" stroke-width="2.2"/>'
        '<circle cx="60" cy="60" r="9" fill="#facc15" stroke="#a16207" stroke-width="1.8"/>'
        '<circle cx="60" cy="60" r="4" fill="#854d0e"/>',
    ),
    "groundnut_oil": (
        "#b45309", "#ffedd5", "Groundnut Oil",
        '<path d="M53 20 H67 V28 L76 40 V80 A5 5 0 0 1 71 85 H49 A5 5 0 0 1 44 80 V40 L53 28 Z" fill="#fed7aa" stroke="#9a3412" stroke-width="2.2"/>'
        '<path d="M60 50 C55 57 54 63 54 67 A6 6 0 0 0 66 67 C66 63 65 57 60 50 Z" fill="#d97706"/>',
    ),
    "rice_bran_oil": (
        "#15803d", "#fef9c3", "Rice Bran Oil",
        '<path d="M53 20 H67 V28 L76 40 V80 A5 5 0 0 1 71 85 H49 A5 5 0 0 1 44 80 V40 L53 28 Z" fill="#fef08a" stroke="#15803d" stroke-width="2.2"/>'
        '<rect x="46" y="52" width="28" height="14" fill="#22c55e" opacity="0.3"/>',
    ),
    "mustard_oil": (
        "#a16207", "#fef3c7", "Mustard Oil",
        '<path d="M53 20 H67 V28 L76 40 V80 A5 5 0 0 1 71 85 H49 A5 5 0 0 1 44 80 V40 L53 28 Z" fill="#fde047" stroke="#854d0e" stroke-width="2.2"/>'
        '<path d="M60 49 C54 57 53 63 53 67 A7 7 0 0 0 67 67 C67 63 66 57 60 49 Z" fill="#b45309"/>',
    ),
    # Spices
    "turmeric_powder": (
        "#ca8a04", "#fef9c3", "Turmeric",
        '<rect x="40" y="32" width="40" height="50" rx="5" fill="#facc15" stroke="#a16207" stroke-width="2.2"/>'
        '<rect x="40" y="24" width="40" height="8" rx="2" fill="#854d0e"/>'
        '<path d="M46 66 Q60 52 74 66 Z" fill="#eab308"/>',
    ),
    "red_chilli_powder": (
        "#dc2626", "#fee2e2", "Red Chilli",
        '<rect x="40" y="32" width="40" height="50" rx="5" fill="#fecaca" stroke="#b91c1c" stroke-width="2.2"/>'
        '<rect x="40" y="24" width="40" height="8" rx="2" fill="#991b1b"/>'
        '<path d="M50 48 Q64 56 68 72 Q56 68 50 48 Z" fill="#dc2626"/>',
    ),
    "coriander_powder": (
        "#15803d", "#dcfce7", "Coriander",
        '<rect x="40" y="32" width="40" height="50" rx="5" fill="#bbf7d0" stroke="#15803d" stroke-width="2.2"/>'
        '<rect x="40" y="24" width="40" height="8" rx="2" fill="#166534"/>'
        '<circle cx="60" cy="58" r="8" fill="#22c55e"/>',
    ),
    "garam_masala": (
        "#9a3412", "#ffedd5", "Garam Masala",
        '<rect x="40" y="32" width="40" height="50" rx="5" fill="#fed7aa" stroke="#9a3412" stroke-width="2.2"/>'
        '<rect x="40" y="24" width="40" height="8" rx="2" fill="#7c2d12"/>'
        '<polygon points="60,46 64,55 73,55 66,61 68,70 60,64 52,70 54,61 47,55 56,55" fill="#c2410c"/>',
    ),
    # Bakery
    "bread": (
        "#b45309", "#fef3c7", "White Bread",
        '<path d="M36 52 C36 34 84 34 84 52 V78 A5 5 0 0 1 79 83 H41 A5 5 0 0 1 36 78 Z" fill="#fef3c7" stroke="#b45309" stroke-width="2.4"/>'
        '<path d="M44 52 C44 42 76 42 76 52 V76 H44 Z" fill="#ffffff"/>',
    ),
    "brown_bread": (
        "#78350f", "#ffedd5", "Brown Bread",
        '<path d="M36 52 C36 34 84 34 84 52 V78 A5 5 0 0 1 79 83 H41 A5 5 0 0 1 36 78 Z" fill="#d97706" opacity="0.55" stroke="#78350f" stroke-width="2.4"/>'
        '<path d="M44 52 C44 42 76 42 76 52 V76 H44 Z" fill="#fed7aa"/>',
    ),
    "rusk": (
        "#b45309", "#fef3c7", "Crispy Rusk",
        '<rect x="34" y="42" width="32" height="38" rx="6" transform="rotate(-10 50 61)" fill="#fde68a" stroke="#92400e" stroke-width="2"/>'
        '<rect x="52" y="40" width="32" height="38" rx="6" transform="rotate(8 68 59)" fill="#f59e0b" opacity="0.6" stroke="#92400e" stroke-width="2"/>',
    ),
    # Personal Care
    "toothpaste": (
        "#0284c7", "#e0f2fe", "Toothpaste",
        '<polygon points="32,68 78,34 86,44 42,78" fill="#bae6fd" stroke="#0369a1" stroke-width="2.2" stroke-linejoin="round"/>'
        '<rect x="78" y="30" width="8" height="10" rx="2" transform="rotate(-38 82 35)" fill="#0284c7"/>',
    ),
    "bath_soap": (
        "#db2777", "#fce7f3", "Bath Soap",
        '<rect x="32" y="44" width="56" height="34" rx="14" fill="#fbcfe8" stroke="#be185d" stroke-width="2.2"/>'
        '<circle cx="44" cy="34" r="5" fill="#f9a8d4" opacity="0.7"/>'
        '<circle cx="76" cy="34" r="4" fill="#f9a8d4" opacity="0.7"/>',
    ),
    "shampoo": (
        "#0f766e", "#ccfbf1", "Shampoo",
        '<rect x="44" y="38" width="32" height="46" rx="7" fill="#99f6e4" stroke="#0f766e" stroke-width="2.2"/>'
        '<path d="M56 38 V26 H64 V38 M48 24 H68" fill="none" stroke="#0f766e" stroke-width="2.4" stroke-linecap="round"/>',
    ),
    # Household
    "dishwash_gel": (
        "#ca8a04", "#fef9c3", "Dishwash Gel",
        '<path d="M46 36 H74 L78 80 A5 5 0 0 1 73 85 H47 A5 5 0 0 1 42 80 Z" fill="#fde047" stroke="#a16207" stroke-width="2.2"/>'
        '<rect x="54" y="24" width="12" height="12" rx="2" fill="#eab308" stroke="#a16207" stroke-width="2"/>',
    ),
    "detergent_powder": (
        "#2563eb", "#dbeafe", "Detergent",
        '<rect x="38" y="30" width="44" height="54" rx="5" fill="#93c5fd" stroke="#1d4ed8" stroke-width="2.2"/>'
        '<circle cx="60" cy="56" r="11" fill="#ffffff" opacity="0.8"/>'
        '<circle cx="72" cy="40" r="4" fill="#ffffff" opacity="0.8"/>',
    ),
    "floor_cleaner": (
        "#059669", "#d1fae5", "Floor Cleaner",
        '<path d="M44 36 H72 L78 80 A5 5 0 0 1 73 85 H45 A5 5 0 0 1 40 80 Z" fill="#6ee7b7" stroke="#047857" stroke-width="2.2"/>'
        '<path d="M52 36 V25 H74 L80 30" fill="none" stroke="#047857" stroke-width="2.4" stroke-linecap="round"/>',
    ),
    # Beverages
    "tea": (
        "#0f766e", "#dcfce7", "Tea",
        '<path d="M38 44 H74 V72 A12 12 0 0 1 62 84 H50 A12 12 0 0 1 38 72 Z" fill="#a7f3d0" stroke="#0f766e" stroke-width="2.2"/>'
        '<path d="M74 50 H82 A6 6 0 0 1 88 56 V62 A6 6 0 0 1 82 68 H74" fill="none" stroke="#0f766e" stroke-width="2.2"/>'
        '<path d="M48 32 Q51 25 48 20 M60 32 Q63 25 60 20" fill="none" stroke="#0f766e" stroke-width="2" stroke-linecap="round"/>',
    ),
    "instant_coffee": (
        "#78350f", "#fef3c7", "Instant Coffee",
        '<rect x="42" y="34" width="36" height="48" rx="6" fill="#92400e" opacity="0.85" stroke="#451a03" stroke-width="2.2"/>'
        '<rect x="44" y="25" width="32" height="9" rx="3" fill="#451a03"/>'
        '<ellipse cx="60" cy="58" rx="9" ry="6" fill="#fde68a"/>',
    ),
    "packaged_drinking_water": (
        "#0284c7", "#e0f2fe", "Drinking Water",
        '<rect x="48" y="26" width="24" height="58" rx="7" fill="#bae6fd" stroke="#0284c7" stroke-width="2.2"/>'
        '<rect x="54" y="18" width="12" height="8" rx="2" fill="#0369a1"/>'
        '<rect x="48" y="46" width="24" height="16" fill="#0284c7" opacity="0.35"/>',
    ),
}


def product_name_to_slug(name: str) -> str:
    """Convert a catalog product name (stripping Premium) into a safe SVG slug."""
    cleaned = re.sub(r"\bpremium\b", "", normalize_text(name)).strip()
    slug = re.sub(r"[^a-z0-9]+", "_", cleaned).strip("_")
    return slug if slug in _PRODUCT_SPECS else "default"


def product_svg_relative_path(name: str) -> str | None:
    """Return relative SVG path for a base product name if bespoke art exists."""
    slug = product_name_to_slug(name)
    if slug == "default":
        return None
    return f"assets/images/products_svg/{slug}.svg"


def ensure_product_svgs(base_dir: Path) -> dict[str, Path]:
    """Generate bespoke SVG illustrations for all 50 base catalog product types."""
    out_dir = base_dir / "assets" / "images" / "products_svg"
    out_dir.mkdir(parents=True, exist_ok=True)
    created: dict[str, Path] = {}

    for slug, (fg, bg, label, artwork) in _PRODUCT_SPECS.items():
        safe_label = html.escape(label, quote=True)
        svg_content = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" '
            f'role="img" aria-label="{safe_label}">\n'
            f'  <defs>\n'
            f'    <linearGradient id="pbg-{slug}" x1="0" y1="0" x2="1" y2="1">\n'
            f'      <stop offset="0%" stop-color="{bg}"/>\n'
            f'      <stop offset="100%" stop-color="#ffffff"/>\n'
            f'    </linearGradient>\n'
            f'  </defs>\n'
            f'  <rect width="120" height="120" rx="16" fill="url(#pbg-{slug})"/>\n'
            f'  {artwork}\n'
            f'  <text x="60" y="106" text-anchor="middle" font-family="system-ui, -apple-system, sans-serif" '
            f'font-size="9.5" font-weight="700" fill="{fg}">{safe_label}</text>\n'
            f'</svg>\n'
        )
        out_path = out_dir / f"{slug}.svg"
        out_path.write_text(svg_content, encoding="utf-8")
        created[slug] = out_path

    return created
