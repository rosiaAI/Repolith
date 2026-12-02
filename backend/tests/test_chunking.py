from repolith.analysis.chunking import ChunkSpan, analyze_python


def test_finds_decorated_functions_classes_and_methods():
    source = (
        "import helpers\n"
        "\n"
        "@(\n"
        "    wrapper\n"
        ")\n"
        "@track\n"
        "def example():\n"
        "    return 42\n"
        "\n"
        "@model\n"
        "class Catalog:\n"
        "    @staticmethod\n"
        "    async def price():\n"
        "        def normalize():\n"
        "            return 5\n"
        "        return normalize()\n"
        "\n"
        "value = example()\n"
    )

    result = analyze_python(source)

    assert result.parse_status == "parsed"
    assert result.warning is None
    assert result.chunks == [
        ChunkSpan("module", None, 1, 2),
        ChunkSpan("function", "example", 3, 8),
        ChunkSpan("class", "Catalog", 10, 16),
        ChunkSpan("method", "Catalog.price", 12, 16),
        ChunkSpan("function", "Catalog.price.normalize", 14, 15),
        ChunkSpan("module", None, 17, 18),
    ]


def test_windows_cover_a_long_definition_with_overlap():
    source = "def long():\n" + "    value += 1\n" * 160 + "    return value"

    assert analyze_python(source).chunks == [
        ChunkSpan("function", "long", 1, 80),
        ChunkSpan("function", "long", 71, 150),
        ChunkSpan("function", "long", 141, 162),
    ]


def test_falls_back_to_lines_on_syntax_error():
    result = analyze_python("value = 1\ndef broken(:\n" + "    pass\n" * 79)

    assert result.parse_status == "fallback"
    assert result.warning == "Синтаксическая ошибка Python на строке 2."
    assert result.chunks == [ChunkSpan("fallback", None, 1, 80), ChunkSpan("fallback", None, 71, 81)]


def test_ignores_blank_windows():
    assert analyze_python("\n" * 100).chunks == []
