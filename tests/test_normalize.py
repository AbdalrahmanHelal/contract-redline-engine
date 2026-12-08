from redline.normalize import extend_over_dropped, normalize, normalize_with_map


def test_quotes_dashes_and_spaces_fold():
    assert normalize("The  Supplier’s  “fee” – net") == "the supplier's \"fee\" - net"


def test_index_map_points_back_to_original_characters():
    text = "a  “B”"
    norm, idx = normalize_with_map(text)
    assert norm == 'a "b"'
    assert [text[i] for i in idx] == ["a", " ", "“", "B", "”"]


def test_arabic_presentation_details_fold():
    assert normalize("يومـاً") == normalize("يوما")
    assert normalize("أحمد إلى آخر") == normalize("احمد الي اخر")
    assert normalize("تَختصُّ") == "تختص"


def test_extend_over_dropped_takes_trailing_marks():
    text = "يوماً x"
    assert extend_over_dropped(text, 4) == 5
    assert extend_over_dropped(text, 6) == 6
