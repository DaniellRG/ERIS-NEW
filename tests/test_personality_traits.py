import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

def test_get_traits_returns_dict():
    from core.personality_traits import get_traits
    t = get_traits()
    assert isinstance(t, dict)
    assert "sarcasmo" in t
    assert "humor" in t
    assert "ternura" in t

def test_all_values_between_0_and_1():
    from core.personality_traits import get_traits
    t = get_traits()
    for k, v in t.items():
        assert 0.0 <= v <= 1.0, f"{k} = {v} fuera de rango"

def test_get_specific_trait():
    from core.personality_traits import get
    v = get("calidez")
    assert 0.0 <= v <= 1.0

def test_to_prompt_injection_has_all_traits():
    from core.personality_traits import to_prompt_injection
    text = to_prompt_injection()
    assert "Sarcasmo" in text
    assert "Humor" in text
    assert "Ternura" in text
    assert "Espontaneidad" in text
    assert "[CARÁCTER DE ERIS]" in text

def test_tool_status():
    from core.personality_traits import personality_traits_tool
    result = personality_traits_tool({"action": "status"})
    assert "sarcasmo" in result
    assert "%" in result

def test_tool_injection():
    from core.personality_traits import personality_traits_tool
    result = personality_traits_tool({"action": "injection"})
    assert "[CARÁCTER DE ERIS]" in result
