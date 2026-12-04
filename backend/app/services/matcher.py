import re
from typing import Optional, Tuple, Set
from rapidfuzz import fuzz
from backend.app.config import settings

VERSION_TOKENS = {
    "live", "acoustic", "acustico", "ao vivo", "remix", "instrumental",
    "radio edit", "extended", "deluxe", "orchestral", "demo",
    "unplugged", "club mix"
}

REMASTER_PATTERNS = [
    r"\(?\s*remaster(ed)?(\s+\d{4})?\s*\)?",
    r"\[?\s*remaster(ed)?(\s+\d{4})?\s*\]?",
    r"-\s*remaster(ed)?(\s+\d{4})?",
    r"-\s*\d{4}\s+remaster(ed)?",
    r"\(?\s*\d{4}\s+remaster(ed)?\s*\)?",
    r"-\s*\d{4}\s+mix",
    r"\(?\s*\d{4}\s+mix\s*\)?",
]

NOISE_PATTERNS = [
    r"\(?\s*official\s+(music\s+)?video\s*\)?",
    r"\(?\s*official\s+audio\s*\)?",
    r"\(?\s*official\s+visualizer\s*\)?",
    r"\(?\s*official\s+lyric\s+video\s*\)?",
    r"\(?\s*lyric\s+video\s*\)?",
    r"\(?\s*lyrics\s*\)?",
    r"\(?\s*clipe\s+oficial\s*\)?",
    r"\(?\s*video\s+oficial\s*\)?",
    r"\(?\s*video\s+clipe\s*\)?",
    r"\(?\s*audio\s+oficial\s*\)?",
    r"\[?\s*hq\s*\]?",
    r"\[?\s*hd\s*\]?",
    r"\[?\s*4k\s*\]?",
    r"\|\s*official\s+audio",
    r"\|\s*official\s+video",
]

FEAT_PATTERNS = [
    r"\(?\s*(?:feat\.?|ft\.?|participação|part\.)\s+[^)]+\)?",
    r"\[?\s*(?:feat\.?|ft\.?|participação|part\.)\s+[^\]]+\]?",
    r"-\s*(?:feat\.?|ft\.?|participação|part\.)\s+.+$",
]

def clean_title(title: str, strip_remaster: bool = True, strip_feat: bool = True) -> str:
    """Remove ruídos comuns de títulos de vídeos (Official Audio, Videoclipe, etc.), preservando termos de versão como Live/Remix."""
    cleaned = title
    for pattern in NOISE_PATTERNS:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)
    
    if strip_remaster:
        for pattern in REMASTER_PATTERNS:
            cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)

    if strip_feat:
        for pattern in FEAT_PATTERNS:
            cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)

    # Remover palavras genéricas de sufixo como 'version', 'versão'
    cleaned = re.sub(r"\b(version|versão|versao)\b", "", cleaned, flags=re.IGNORECASE)

    # Limpar pontuações e caracteres que causam ruído em comparações
    cleaned = re.sub(r"[?!,;:.]", " ", cleaned)

    # Limpar parênteses vazios resultantes
    cleaned = re.sub(r"\(\s*\)", "", cleaned)
    cleaned = re.sub(r"\[\s*\]", "", cleaned)

    # Limpar caracteres pontuais isolados como |, # ou /
    cleaned = re.sub(r"[|#/]", " ", cleaned)

    # Limpar traços ou barras soltas no início ou final
    cleaned = re.sub(r"\s+-\s*$", "", cleaned)
    cleaned = re.sub(r"^\s*-\s+", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip()

def extract_version_tokens(text: str) -> Set[str]:
    """Extrai marcadores específicos de versão (Live, Acoustic, Remix, etc.)."""
    lowered = text.lower()
    found = set()
    for token in VERSION_TOKENS:
        if re.search(r"\b" + re.escape(token) + r"\b", lowered):
            found.add(token)
    return found

def normalize_artist(artist: str) -> str:
    """Normaliza nomes de artistas (remove pontuações extras e substitui conectivos comuns)."""
    lowered = artist.lower()
    lowered = re.sub(r"\s+feat\.?\s+", " & ", lowered)
    lowered = re.sub(r"\s+ft\.?\s+", " & ", lowered)
    lowered = re.sub(r"\s+with\s+", " & ", lowered)
    lowered = re.sub(r"\s+e\s+", " & ", lowered)
    return lowered.strip()

def calculate_duration_diff(duration_ms1: int, duration_ms2: int) -> float:
    """Calcula a diferença absoluta de duração em segundos."""
    return abs(duration_ms1 - duration_ms2) / 1000.0

def match_tracks(
    title1: str,
    artist1: str,
    duration_ms1: int,
    title2: str,
    artist2: str,
    duration_ms2: int,
    max_duration_diff: Optional[float] = None,
    allow_live_variance: bool = False
) -> Tuple[bool, float, float, str]:
    """
    Avalia se duas faixas correspondem exatamente à mesma música e versão.
    
    Retorna:
        (is_exact_match: bool, score: float, duration_diff_sec: float, reason: str)
    """
    if max_duration_diff is None:
        max_duration_diff = float(settings.MAX_DURATION_DIFF)

    diff_sec = calculate_duration_diff(duration_ms1, duration_ms2)

    # 1. Verificação de marcadores críticos de versão (remix, acústico, instrumental)
    v1 = extract_version_tokens(title1)
    v2 = extract_version_tokens(title2)
    critical_tokens = {"remix", "acoustic", "acustico", "instrumental"}
    crit1 = v1.intersection(critical_tokens)
    crit2 = v2.intersection(critical_tokens)
    if crit1 != crit2:
        return False, 10.0, diff_sec, f"Discrepância de versão: '{crit1}' vs '{crit2}'"

    # Verificação de Ao Vivo / Live:
    # Se allow_live_variance=True e a diferença de tempo for pequena (<= 3.5s),
    # tolera quando uma plataforma coloca '(Ao Vivo)' no título e a outra não
    live_tokens = {"live", "ao vivo"}
    l1 = bool(v1.intersection(live_tokens))
    l2 = bool(v2.intersection(live_tokens))
    if l1 != l2:
        if not (allow_live_variance and diff_sec <= 3.5):
            return False, 10.0, diff_sec, f"Discrepância de versão: ao vivo vs estúdio (diff={diff_sec:.1f}s)"

    # 2. Limpeza de ruídos dos títulos (removendo tags remaster/video e feat)
    clean1 = clean_title(title1, strip_remaster=True, strip_feat=True)
    clean2 = clean_title(title2, strip_remaster=True, strip_feat=True)

    # 3. Similaridade de título
    title_sort = fuzz.token_sort_ratio(clean1.lower(), clean2.lower())
    title_set = fuzz.token_set_ratio(clean1.lower(), clean2.lower())
    title_ratio = fuzz.ratio(clean1.lower(), clean2.lower())
    effective_title_sim = max(title_sort, title_set, title_ratio)

    # Verificação de pot-pourri / medley:
    # Se um título é composto (ex: "Temporal De Amor / Página De Amigos / Não Olha Assim")
    # e o outro representa uma das faixas do medley com duração similar
    if effective_title_sim < 78.0 and ("/" in title1 or "/" in title2 or "pot-pourri" in title1.lower() or "pot-pourri" in title2.lower()):
        parts1 = [clean_title(p) for p in re.split(r"[/|]|pot-pourri:?", title1, flags=re.IGNORECASE) if len(clean_title(p)) >= 3]
        parts2 = [clean_title(p) for p in re.split(r"[/|]|pot-pourri:?", title2, flags=re.IGNORECASE) if len(clean_title(p)) >= 3]
        best_sub_sim = 0.0
        for p1 in parts1:
            for p2 in parts2:
                sub_sim = max(
                    fuzz.token_sort_ratio(p1.lower(), p2.lower()),
                    fuzz.ratio(p1.lower(), p2.lower()),
                    fuzz.token_set_ratio(p1.lower(), p2.lower())
                )
                if sub_sim > best_sub_sim:
                    best_sub_sim = sub_sim
        if best_sub_sim >= 85.0 and diff_sec <= 5.0:
            effective_title_sim = best_sub_sim

    if effective_title_sim < 78.0:
        return False, effective_title_sim, diff_sec, f"Similaridade de título insuficiente ({effective_title_sim:.1f}%)"

    # 4. Similaridade de artista
    norm_art1 = normalize_artist(artist1)
    norm_art2 = normalize_artist(artist2)
    art_token_set = fuzz.token_set_ratio(norm_art1, norm_art2)
    art_partial = fuzz.partial_ratio(norm_art1, norm_art2)

    if (len(norm_art1) >= 4 and len(norm_art2) >= 4) and (norm_art1 in norm_art2 or norm_art2 in norm_art1):
        art_sim = max(art_token_set, art_partial, 85.0)
    else:
        arts1 = [a.strip() for a in norm_art1.replace('&', ',').split(',') if a.strip()]
        arts2 = [a.strip() for a in norm_art2.replace('&', ',').split(',') if a.strip()]
        has_primary_match = any(
            fuzz.ratio(a1, a2) >= 80 for a1 in arts1 for a2 in arts2 if len(a1) >= 3 and len(a2) >= 3
        )
        if has_primary_match:
            art_sim = max(art_token_set, art_partial, 90.0)
        else:
            art_sim = max(art_token_set, art_partial if min(len(norm_art1), len(norm_art2)) >= 5 else 0.0)

    # Permitir artista se o título for extremamente próximo e tempo quase idêntico (transliterações de catálogo)
    if art_sim < 75.0:
        if effective_title_sim >= 95.0 and diff_sec <= 2.0:
            art_sim = 85.0
        else:
            return False, (effective_title_sim + art_sim) / 2.0, diff_sec, f"Artista divergente ({art_sim:.1f}%)"

    # 5. Verificação de tempo adaptativa:
    # Se título e artista coincidem com precisão máxima (>= 90% e >= 85%):
    # - Para faixas longas (>= 350s / ~6 min, ex: Pink Floyd, Lynyrd Skynyrd), permite até 15.0s (crossfades de álbum)
    # - Para faixas regulares com título e artista exatos, permite até 7.5s (silêncio de estúdio e fadeouts)
    if effective_title_sim >= 90.0 and art_sim >= 85.0:
        allowed_max_diff = 15.0 if max(duration_ms1, duration_ms2) >= 350000 else 7.5
    else:
        allowed_max_diff = max_duration_diff

    if diff_sec > allowed_max_diff:
        return False, 0.0, diff_sec, f"Diferença de tempo excessiva ({diff_sec:.1f}s > {allowed_max_diff:.1f}s)"

    # 6. Cálculo da pontuação final
    duration_factor = max(0.0, 1.0 - (diff_sec / (allowed_max_diff + 0.1)))
    overall_score = (effective_title_sim * 0.5) + (art_sim * 0.35) + (duration_factor * 15.0)

    if overall_score >= 78.0:
        return True, overall_score, diff_sec, "Correspondência exata confirmada"

    return False, overall_score, diff_sec, f"Score geral insuficiente ({overall_score:.1f})"
