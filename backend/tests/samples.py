"""Synthetic claim drafts for tests and scripts/render_sample_pdfs.py. All personal
details are invented."""

from models.documents import DOCUMENT_TITLE, ClaimDraft, Party

COURT = "בית המשפט לתביעות קטנות - רחוב שוקן, תל אביב יפו"


def person(first: str = "דנה", last: str = "לוי", **fields) -> Party:
    values = {
        "kind": "individual",
        "first_name": first,
        "last_name": last,
        "name": "",
        "id_type": "id_card",
        "id_number": "000000018",
        "street": "רחוב הדוגמה 5",
        "apartment": "",
        "city": "תל אביב",
        "phone": "050-0000000",
        "email": "dana@example.com",
        "minor": False,
    }
    return Party.model_validate(values | fields)


def organization(name: str = "מזגנים לדוגמה בע״מ", **fields) -> Party:
    values = {
        "kind": "organization",
        "first_name": "",
        "last_name": "",
        "name": name,
        "id_type": "company",
        "id_number": "510000000",
        "street": "שדרות הבדיקה 10",
        "apartment": "",
        "city": "תל אביב",
        "phone": "03-0000000",
        "email": "",
        "minor": False,
    }
    return Party.model_validate(values | fields)


def claim(**fields) -> ClaimDraft:
    """A complete draft for the air conditioner scenario."""
    values = {
        "title": DOCUMENT_TITLE,
        "plaintiffs": [person()],
        "defendants": [organization()],
        "factual_background": (
            "ביום 5.11.2026 רכשה התובעת מהנתבעת מזגן בסך 3,200 ₪ (קבלה מס' 1234).\n\n"
            "כשבועיים לאחר הרכישה המזגן הפסיק לפעול.\n\n"
            "התובעת פנתה לנתבעת שלוש פעמים, והנתבעת סירבה לתקן את המזגן או להחזיר את כספה."
        ),
        "cause_of_action": "הנתבעת מכרה מוצר פגום ולא עמדה בחובתה לתקנו או להשיב את התמורה.",
        "requested_relief": "בית המשפט מתבקש לחייב את הנתבעת לשלם לתובעת 3,200 ₪.",
        "additional_demand": None,
        "appendices": "קבלה על רכישת המזגן\nצילומי מסך של הפניות לחנות",
        "witnesses": "",
        "claims_last_year": 0,
        "court_basis": "defendant_business",
        "court_locality": "תל אביב",
        "court": COURT,
        "hearing_preferences": ["courtroom"],
        "hearing_reason": "",
    }
    return ClaimDraft.model_validate(values | fields)


LONG_PARAGRAPH = " ".join(
    f"ביום {day}.10.2026 פניתי שוב לנציג החברה (Example Ltd) בטלפון 03-0000000, "
    "ונאמר לי שהבקשה מטופלת ושאקבל תשובה בתוך שבוע, אך תשובה לא התקבלה."
    for day in range(1, 29)
)


def samples() -> dict[str, ClaimDraft]:
    """Representative drafts: short, long (continuation pages), multiple parties and
    missing details."""
    return {
        "short": claim(),
        "long": claim(
            factual_background="\n\n".join(
                [LONG_PARAGRAPH] + [f"פסקה נוספת מספר {i}." for i in range(12)]
            ),
            appendices="\n".join(f"מסמך מספר {i}" for i in range(1, 9)),
        ),
        "parties": claim(
            plaintiffs=[
                person(),
                person("יוסי", "כהן", id_type="passport", id_number="P1234567"),
                person("נועה", "כהן", minor=True),
            ],
            defendants=[
                organization(),
                person("אבי", "מזרחי", id_type="business_number", id_number="012345678"),
                organization("עמותת הדוגמה", id_type="association", id_number="580000000"),
                person("רון", "שמש", id_number=""),
                organization("חברה שלישית בע״מ"),
                person("טל", "אלון", kind=None, id_type=None),
            ],
            witnesses="משה ישראלי, שכן\nרות לוי",
            additional_demand="repair",
            hearing_preferences=["video", "written"],
            hearing_reason="התובעת מתגוררת רחוק מבית המשפט.",
        ),
        "missing": claim(
            plaintiffs=[person(id_number="", phone="", email="")],
            defendants=[organization(street="[להשלים: כתובת הנתבעת]", id_number="")],
            requested_relief="בית המשפט מתבקש לחייב את הנתבעת לשלם [להשלים: סכום התביעה].",
            claims_last_year=None,
            court_basis=None,
            court_locality="",
            court="",
            hearing_preferences=[],
        ),
    }
