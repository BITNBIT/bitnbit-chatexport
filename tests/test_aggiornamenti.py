import aggiornamenti as a


def test_confronto_versioni():
    assert a.piu_nuova("1.1.0", "1.0.0")
    assert a.piu_nuova("v2.0", "1.9.9")
    assert not a.piu_nuova("1.0.0", "1.0.0")
    assert not a.piu_nuova("1.0.9", "1.1.0")
    assert not a.piu_nuova("prova", "1.0.0")


def test_rete_assente_non_rompe(monkeypatch):
    def guasto(*args, **kwargs):
        raise OSError("rete assente")
    monkeypatch.setattr(a.urllib.request, "urlopen", guasto)
    r = a.versione_nuova("1.1.0")
    assert r["nuova"] is None and r["errore"] and r["url"].startswith("https://github.com/")
