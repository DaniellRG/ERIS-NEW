"""Study mode: a PDF explained by parts, questions one at a time and a mark."""
import io
import json

import pytest

from actions.study_mode import study_mode as tool
from core import study as st

T0 = 1_800_000_000.0


def make_pdf(path, pages):
    from reportlab.pdfgen import canvas
    paper = canvas.Canvas(str(path))
    for lines in pages:
        for i, line in enumerate(lines):
            paper.drawString(40, 800 - 14 * i, line)
        paper.showPage()
    paper.save()
    return path


CELL = ["La mitocondria produce la energia de la celula mediante la respiracion celular."] * 30
LEAF = ["El cloroplasto hace la fotosintesis con la luz del sol y guarda azucar."] * 30


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "DATA_FILE", tmp_path / "data" / "study.json")
    monkeypatch.setattr(st, "PART_CHARS", 2600)
    folder = tmp_path / "Downloads"
    folder.mkdir()
    monkeypatch.setattr("core.user_folders.folder",
                        lambda kind: folder if kind == "downloads" else tmp_path / "nothing")
    make_pdf(folder / "Biología celular.pdf", [CELL, LEAF])
    return folder


@pytest.fixture
def teacher(monkeypatch):
    """The model: two questions, then the verdicts of the test."""
    said = {"asked": [], "verdicts": []}

    def chat(prompt, **kw):
        said["asked"].append(prompt)
        if "Escribí" in prompt:
            return '```json\n' + json.dumps([{"pregunta": "¿Qué hace la mitocondria?", "respuesta": "Produce energía."},
                                             {"pregunta": "¿Y el cloroplasto?", "respuesta": "Fotosíntesis."},
                                             {"pregunta": ""}]) + '\n```'
        return said["verdicts"].pop(0)
    monkeypatch.setattr("core.model_router.quick_chat", chat)
    return said


def test_the_whole_lesson(desk, teacher):
    opened = tool({"action": "open", "file": "biologia"})
    assert "2 páginas, 2 partes" in opened and "mitocondria" in opened
    first = tool({"action": "explain"})
    assert "Parte 1 de 2" in first and "página 1" in first and "cloroplasto" not in first
    assert "última parte" in tool({"action": "explain"})
    assert "Toca la prueba" in tool({"action": "explain"})
    asked = tool({"action": "quiz", "questions": 2})
    assert "¿Qué hace la mitocondria?" in asked and "cloroplasto" not in asked
    assert "Pregunta 1 de 2" in st.note() and "action=answer" in st.note()
    teacher["verdicts"] = ['{"puntos": 1, "comentario": "Perfecto."}']
    second = tool({"action": "answer", "text": "da energía a la célula"})
    assert "Bien. Perfecto." in second and "¿Y el cloroplasto?" in second
    end = tool({"action": "answer", "text": "ni idea"})
    assert "Lo correcto: Fotosíntesis." in end and "sacó 5 sobre 10" in end and "Para repasar: ¿Y el cloroplasto?" in end
    assert "5/10" in tool({"action": "status"})
    assert "No hay ninguna prueba" in tool({"action": "answer", "text": "algo"})


def test_what_he_failed_is_asked_again_next_time(desk, teacher):
    tool({"action": "open"})
    tool({"action": "quiz", "questions": 2})
    for _ in range(2):
        tool({"action": "answer", "text": "no sé"})
    tool({"action": "quiz"})
    assert "Antes falló" in teacher["asked"][-1] and "¿Y el cloroplasto?" in teacher["asked"][-1]


def test_an_answer_nobody_could_mark_is_asked_again(desk, teacher):
    tool({"action": "open"})
    tool({"action": "quiz"})
    teacher["verdicts"] = ["no sé qué decir", '{"puntos": 7}', '{"puntos": 0.5, "comentario": "Falta el sol."}']
    assert "otra vez" in tool({"action": "answer", "text": "algo"})
    assert "otra vez" in tool({"action": "answer", "text": "algo"})
    assert "A medias. Falta el sol." in tool({"action": "answer", "text": "algo"})


def test_a_model_that_is_down_is_said(desk, monkeypatch):
    def down(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr("core.model_router.quick_chat", down)
    tool({"action": "open"})
    assert "Ningún modelo" in tool({"action": "quiz"})


def test_it_finds_the_document_he_means(desk):
    assert st.find("el pdf de biología celular").name == "Biología celular.pdf"
    assert st.find(str(desk / "Biología celular.pdf")).name == "Biología celular.pdf"
    make_pdf(desk / "Biología marina.pdf", [LEAF])
    with pytest.raises(st.StudyError, match="varios"):
        st.find("biologia")
    with pytest.raises(st.StudyError, match="No encontré"):
        st.find("química")
    (desk / "x.exe").write_bytes(b"1")
    with pytest.raises(st.StudyError, match="no lo sé leer"):
        st.find(str(desk / "x.exe"))


def test_a_topic_picks_its_part(desk):
    tool({"action": "open"})
    assert "página 2" in tool({"action": "explain", "topic": "la fotosíntesis"})
    assert "no se habla" in tool({"action": "explain", "topic": "volcanes"})
    assert "tiene 2 partes" in tool({"action": "explain", "part": 9})


def test_a_scanned_page_is_read_with_the_eyes(desk, monkeypatch):
    from PIL import Image
    Image.new("RGB", (400, 300), "white").save(desk / "Escaneado.pdf")
    monkeypatch.setattr(st, "_ocr", lambda picture: "Texto que estaba en la foto de la hoja. " * 5)
    assert "foto de la hoja" in st.read(desk / "Escaneado.pdf")[0]
    st._texts.clear()
    monkeypatch.setattr(st, "_ocr", lambda picture: "")
    with pytest.raises(st.StudyError, match="no tiene texto"):
        st.read(desk / "Escaneado.pdf")


def test_broken_and_locked_files_are_said(desk):
    (desk / "Roto.pdf").write_bytes(b"%PDF-1.4 nada")
    assert "dañado" in tool({"action": "open", "file": "roto"})
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter()
    writer.append(PdfReader(str(desk / "Biología celular.pdf")))
    writer.encrypt("clave", algorithm="RC4-128")
    with open(desk / "Secreto.pdf", "wb") as f:
        writer.write(f)
    assert "contraseña" in tool({"action": "open", "file": "secreto"})


def test_word_and_long_text_are_cut_in_parts(desk):
    import docx
    document = docx.Document()
    for i in range(80):
        document.add_paragraph(f"Frase número {i} del apunte de historia, con algo más de texto para que ocupe lugar.")
    document.save(desk / "Historia.docx")
    parts = st.cut(st.read(desk / "Historia.docx"))
    assert len(parts) > 2 and all(len(p["text"]) <= st.PART_CHARS * 1.4 for p in parts)
    assert "Frase número 79" in parts[-1]["text"]


def test_minutes_count_without_the_long_breaks(desk):
    st.open_document("", now=T0)
    st.explain(now=T0 + 600)
    st.explain(now=T0 + 600 + 3 * 3600)
    st.stop(now=T0 + 900 + 3 * 3600)
    assert st.since("2000-01-01")["minutes"] == {"Biología celular": 15}


def test_the_note_fades_and_the_progress_stays(desk):
    assert st.note() == ""
    st.open_document("", now=T0)
    st.explain(now=T0 + 60)
    assert "vieron 1 de 2" in st.note(T0 + 120)
    assert st.note(T0 + 60 + st.FRESH_S + 1) == ""
    st.stop()
    assert "Ya habían visto 1" in tool({"action": "open"})


def test_nothing_open_and_strange_actions(desk):
    assert "Todavía no abrimos" in tool({"action": "explain"})
    assert "Todavía no estudiaron" in tool({"action": "status"})
    assert "No había nada" in tool({"action": "stop"})
    assert "Acciones" in tool({"action": "bailar"})


def test_the_old_pdf_tools_work_again(desk, tmp_path, monkeypatch):
    from actions import document_handler, pdf_editor, pdf_manager
    one = make_pdf(tmp_path / "uno.pdf", [CELL])
    two = make_pdf(tmp_path / "dos.pdf", [LEAF])
    assert "mitocondria" in pdf_manager._read_pdf_pypdf2(str(one))
    monkeypatch.setattr(document_handler, "_track_created", lambda *a: None)
    merged = tmp_path / "juntos.pdf"
    assert "fusionados" in document_handler._merge_pdfs({"paths": [str(one), str(two)], "output": str(merged)})
    assert len(st.read(merged)) == 2
    from PIL import Image
    Image.new("RGBA", (200, 80), (255, 0, 0, 255)).save(tmp_path / "firma.png")
    out = pdf_editor.add_signature({"path": str(one), "signature": str(tmp_path / "firma.png")})
    from pypdf import PdfReader
    signed = PdfReader(io.BytesIO((tmp_path / "uno_firmado.pdf").read_bytes()))
    assert "firmado" in out.lower() and len(signed.pages[0].images) == 1
