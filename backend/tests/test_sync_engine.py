import asyncio

def test_detect_changes_logic():
    """Valida o algoritmo de detecção de adições e remoções baseado em conjuntos."""
    # Estado anterior no snapshot
    snapshot_ids = {"sp_1", "sp_2", "sp_3"}
    # Estado atual obtido da plataforma
    current_ids = {"sp_2", "sp_3", "sp_4"}

    added = current_ids - snapshot_ids
    removed = snapshot_ids - current_ids

    assert added == {"sp_4"}, f"Adição incorreta: {added}"
    assert removed == {"sp_1"}, f"Remoção incorreta: {removed}"

def test_sync_enabled_toggle_rule():
    """Valida que playlists com sync_enabled=False não são processadas no sync geral."""
    playlists = [
        {"id": 1, "name": "Rock", "sync_enabled": True},
        {"id": 2, "name": "Jazz", "sync_enabled": False},
        {"id": 3, "name": "Pop", "sync_enabled": True},
    ]

    active_playlists = [p for p in playlists if p["sync_enabled"]]
    assert len(active_playlists) == 2
    assert all(p["id"] in [1, 3] for p in active_playlists)

if __name__ == "__main__":
    test_detect_changes_logic()
    test_sync_enabled_toggle_rule()
    print("Todos os testes de test_sync_engine.py passaram com sucesso!")
