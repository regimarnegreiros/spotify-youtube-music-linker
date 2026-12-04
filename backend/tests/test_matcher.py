try:
    import pytest
except ImportError:
    pytest = None

from backend.app.services.matcher import match_tracks, clean_title, extract_version_tokens, normalize_artist

def test_clean_title_removes_noise():
    assert clean_title("Bohemian Rhapsody (Official Music Video)") == "Bohemian Rhapsody"
    assert clean_title("Hotel California - Official Audio") == "Hotel California"
    assert clean_title("Shape of You [Lyric Video]") == "Shape of You"
    assert clean_title("Evidências (Clipe Oficial) [HQ]") == "Evidências"

def test_extract_version_tokens():
    assert "live" in extract_version_tokens("Hotel California (Live on MTV)")
    assert "acoustic" in extract_version_tokens("Everlong (Acoustic Version)")
    assert "remix" in extract_version_tokens("Levitating (feat. DaBaby) [Don Diablo Remix]")
    assert len(extract_version_tokens("Normal Studio Track")) == 0

def test_exact_match_success():
    is_match, score, diff, reason = match_tracks(
        title1="Bohemian Rhapsody",
        artist1="Queen",
        duration_ms1=354000,
        title2="Bohemian Rhapsody (Official Audio)",
        artist2="Queen",
        duration_ms2=354200
    )
    assert is_match is True
    assert diff <= 3.0
    assert score >= 80.0

def test_reject_duration_divergence():
    is_match, score, diff, reason = match_tracks(
        title1="Shape of You",
        artist1="Ed Sheeran",
        duration_ms1=233000,
        title2="Shape of You",
        artist2="Ed Sheeran",
        duration_ms2=245000
    )
    assert is_match is False
    assert diff > 3.0
    assert "Diferença de tempo excessiva" in reason

def test_reject_live_vs_studio():
    is_match, score, diff, reason = match_tracks(
        title1="Hotel California",
        artist1="Eagles",
        duration_ms1=390000,
        title2="Hotel California (Live)",
        artist2="Eagles",
        duration_ms2=391000
    )
    assert is_match is False
    assert "Discrepância de versão" in reason

def test_accept_remaster_with_same_duration():
    is_match, score, diff, reason = match_tracks(
        title1="Yesterday",
        artist1="The Beatles",
        duration_ms1=125000,
        title2="Yesterday - Remastered 2009",
        artist2="The Beatles",
        duration_ms2=125300
    )
    assert is_match is True
    assert diff <= 3.0

def test_normalize_artist():
    assert normalize_artist("Coldplay feat. BTS") == "coldplay & bts"
    assert normalize_artist("Eminem ft. Rihanna") == "eminem & rihanna"

def test_feat_in_title_matches_cleanly():
    is_match, score, diff, reason = match_tracks(
        title1="Flor E O Beija-Flor - Ao Vivo",
        artist1="Henrique & Juliano, Marília Mendonça",
        duration_ms1=192362,
        title2="Flor E O Beija-Flor (Ao Vivo) (feat. Marília Mendonça)",
        artist2="Henrique, Juliano",
        duration_ms2=193000
    )
    assert is_match is True
    assert diff <= 1.0

def test_live_variance_allowed_when_requested():
    is_match, score, diff, reason = match_tracks(
        title1="Logo Eu",
        artist1="Jorge & Mateus",
        duration_ms1=155720,
        title2="Logo Eu (Ao Vivo)",
        artist2="Jorge & Mateus",
        duration_ms2=156000,
        allow_live_variance=True
    )
    assert is_match is True
    assert diff <= 1.0

if __name__ == "__main__":
    test_clean_title_removes_noise()
    test_extract_version_tokens()
    test_exact_match_success()
    test_reject_duration_divergence()
    test_reject_live_vs_studio()
    test_accept_remaster_with_same_duration()
    test_normalize_artist()
    test_feat_in_title_matches_cleanly()
    test_live_variance_allowed_when_requested()
    print("Todos os 9 testes de test_matcher.py passaram com sucesso!")
