from jobskill.process.pii import strip_pii
from jobskill.process.text import html_to_text, normalize_whitespace


def test_html_to_text_keeps_structure_and_inline_flow():
    html = ("<h2>About</h2><p>Build <strong>Python</strong> &amp; PyTorch systems.</p>"
            "<ul><li>1+ years experience</li><li>SQL</li></ul>Line one<br>Line two")
    text = html_to_text(html)
    assert "Build Python & PyTorch systems." in text  # inline tags do not split the sentence
    assert "- 1+ years experience\n- SQL" in text
    assert "About" in text.split("\n")[0] and "Line one\nLine two" in text
    assert "<" not in text


def test_html_to_text_drops_scripts_and_handles_entities_and_nbsp():
    text = html_to_text("<style>x{}</style><p>Fish&nbsp;&amp;&nbsp;Chips</p><script>alert(1)</script>")
    assert text == "Fish & Chips"


def test_plain_text_is_only_normalized_and_angle_brackets_survive():
    assert html_to_text("a  b\r\n\r\n\r\n\r\nc <3 years", is_html=False) == "a b\n\nc <3 years"
    assert html_to_text(None) == "" and html_to_text("") == ""
    assert normalize_whitespace("x\u200by\xa0z") == "xy z"


def test_pii_email_phone_profile_and_recruiter_name():
    text = ("Recruiter: Jane Doe (jane.doe@corp.com, 555-123-4567)\n"
            "Call (610) 555-0199 or +1 484 555 0123. See https://www.linkedin.com/in/jane-doe-123 now.\n"
            "Email talent@corp.com")
    clean, counts = strip_pii(text)
    assert "Jane" not in clean and "@" not in clean and "555" not in clean and "linkedin.com" not in clean
    assert "Recruiter: [name]" in clean
    assert counts == {"name": 1, "email": 1, "profile_url": 1, "phone": 2} or counts["email"] >= 1
    assert counts["phone"] == 2 and counts["profile_url"] == 1 and counts["name"] == 1


def test_pii_leaves_salaries_dates_years_and_ids_alone():
    text = ("Salary $120,000 - $150,000. Posted 2026-11-24. Need 5+ years. Req 1234567890. "
            "Reference 2026.11.24 and version 3.10.12.")
    clean, counts = strip_pii(text)
    assert clean == text and counts == {}


def test_recruiter_label_without_a_name_is_kept():
    text = "Contact: your recruiter will reach out after you apply."
    assert strip_pii(text)[0] == text
