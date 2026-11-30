"""Publicação deliberada de nova versão dos termos (``--publicar-termos``)."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.seguranca import hash_conteudo
from app.models import TermoVersionado, TipoTermo
from app.seeds import termos as seed_termos
from app.services.termos_service import TermosService

pytestmark = [pytest.mark.db]


async def test_publica_versao_nova_so_do_que_mudou(
    sessao: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed_termos.semear_termos(sessao)
    tipo = TipoTermo.CONSENT_TRANSCRICAO
    anterior = (await TermosService(sessao).vigentes(tipo))[tipo]
    texto = anterior.conteudo_md + "\n\nTexto revisado."
    monkeypatch.setattr(
        seed_termos,
        "TERMOS",
        (
            seed_termos.Def(tipo, anterior.titulo, texto),
            # Igual ao vigente: não pode gerar versão.
            *(
                seed_termos.Def(t.tipo, t.titulo, t.conteudo_md)
                for t in (await TermosService(sessao).vigentes(TipoTermo.TERMOS_USO)).values()
            ),
        ),
    )

    publicados = await seed_termos.publicar_termos_alterados(sessao)

    assert publicados == [(tipo, anterior.versao + 1)]
    await sessao.refresh(anterior)
    # A versão anterior é encerrada, não editada: os aceites dela continuam
    # provando o texto que foi lido.
    assert anterior.vigente_ate is not None
    assert anterior.hash_sha256 == hash_conteudo(anterior.conteudo_md)
    nova = (await TermosService(sessao).vigentes(tipo))[tipo]
    assert nova.versao == anterior.versao + 1
    assert nova.hash_sha256 == hash_conteudo(texto)

    # Rodar de novo não publica nada.
    assert await seed_termos.publicar_termos_alterados(sessao) == []
    versoes = (
        await sessao.execute(select(TermoVersionado.versao).where(TermoVersionado.tipo == tipo))
    ).scalars()
    assert sorted(versoes)[-1] == anterior.versao + 1
