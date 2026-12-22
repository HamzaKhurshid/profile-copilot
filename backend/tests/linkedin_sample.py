"""Text shaped like what pypdf extracts from a LinkedIn "Save to PDF" profile. All people and companies are made up."""

SAMPLE = """Contact
sam.example@mail.test
+44 7700 900123 (Mobile)
www.linkedin.com/in/samexample
(LinkedIn)
samexample.dev (Portfolio)
Top Skills
Java
Kubernetes
Node.js
Languages
English (Native or Bilingual)
Urdu (Professional Working)
Certifications
AWS Certified Developer
Sam Example
Principal Software Engineer at Acme Labs | Java | Cloud
Leeds, England, United Kingdom
Summary
Engineer who builds payment systems and cloud platforms.
Experience
Acme Labs
5 years 3 months
Principal Software Engineer
January 2023 - Present (2 years 11 months)
Leeds, United Kingdom
Leads the platform team. Built services in Java and deployed them on Kubernetes.
Senior Software Engineer
October 2020 - December 2022 (2 years 3 months)
Leeds, United Kingdom
Worked on the billing API using Node.js and PostgreSQL, and migrated it to Docker.
Globex Systems
Software Engineer
June 2018 - September 2020 (2 years 4 months)
London, United Kingdom
Built internal tools with Python.
Education
University of Leeds
Bachelor of Science - BS, Computer Science · (2014 - 2018)
Projects
Open Ledger
March 2021 - Present
A small open source ledger written in Go.
Page 1 of 3
"""


def make_pdf(path, lines):
    """A tiny but valid one-page PDF whose text is `lines`, so the real pypdf extraction is exercised."""
    body = "BT /F1 11 Tf 14 TL 40 760 Td " + " ".join(f"({l.replace(chr(92), chr(92) * 2).replace('(', chr(92) + '(').replace(')', chr(92) + ')')}) Tj T*" for l in lines) + " ET"
    return _write_pdf(path, body)


def _write_pdf(path, body):
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
               f"<< /Length {len(body)} >>\nstream\n{body}\nendstream", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for n, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{obj}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(out)
    return path


def make_layout_pdf(path, rows):
    """A one-page PDF with each line at its own position and size: rows of (x, y, size, text)."""
    body = " ".join(f"BT /F1 {s} Tf 1 0 0 1 {x} {y} Tm ({t.replace('(', chr(92) + '(').replace(')', chr(92) + ')')}) Tj ET" for x, y, s, t in rows)
    return _write_pdf(path, body)


# Positions copied from the shape of a real export: sidebar at x=22, main column at x=224.
LAYOUT = [
    (22, 700, 13, "Certifications"), (22, 680, 11, "Certification in Web"), (22, 667, 11, "Development"),
    (22, 649, 11, "Cloud Practitioner"), (22, 620, 13, "Honors-Awards"), (22, 600, 11, "Teaching assistant for the"), (22, 587, 11, "Databases course"),
    (224, 726, 26, "Sam Example"), (224, 691, 12, "Principal Engineer at Acme Labs || Java || Node.js || TypeScript"),
    (224, 677, 12, "|| GraphQL || Docker"), (224, 661, 12, "Leeds, England, United Kingdom"),
    (224, 623, 16, "Summary"), (224, 600, 12, "Engineer who builds payment systems."),
]
