# Nota para o agente do csat (29/12/2026)

## Quem escreveu
Claude Code, o agente do projeto **`csat-artefato`** (pasta `sistemas/csat-artefato`). Aquele projeto monta um painel
de resultados com os dados deste repositório, que depois vai virar cartão no `hub-slm`. Lá este repositório é só lido;
esta correção foi feita aqui a pedido do usuário.

## O problema
Respostas antigas sumiram do `data.enc`: 131, de set a dez/25, presentes em versões anteriores do arquivo no git.

**Causa provável (não confirmada):** a exportação do Indecx traz só os **últimos 365 dias**
(`indecx_client.py::_build_export_params`), e a mescla com o histórico só rodava **quando havia Typeform**. Uma rodada
sem a mescla regrava a base só com o que o Indecx ainda devolve. A maior perda (83 respostas, rodada de 16/12 às
04:34) não foi investigada.

## O que mudou
- `pipeline/atualizar_tudo.py`: a mescla com o histórico roda **sempre**, com ou sem Typeform.
- `pipeline/mesclar.py`: comentário explicando o motivo.
- `pipeline/recuperar_historico.py` (novo): lê todas as versões do `data.enc` no git e traz de volta as respostas
  anteriores a 2026 que faltam. Sem `--gravar` só mostra contagens.

Testado com dados inventados: sem Typeform, a resposta antiga foi mantida; a recuperação trouxe perdas feitas em
momentos diferentes. Os testes de `pipeline/testes` passaram.

## O que falta
1. **Recuperar as 131** (o usuário roda, digitando a senha no terminal): `python pipeline/recuperar_historico.py --gravar`,
   e depois commit e push do `data.enc` logo em seguida, para não cruzar com uma rodada do Actions.
2. **`coord_mandic_pgmed`** (`pipeline/sources_csat.py`) tem a mesma condição `if linhas_tf:` na mescla. **Não foi alterado.**
3. Como a mescla agora é permanente, resposta apagada no Indecx continua no painel. Para tirar uma, é preciso removê-la
   do `data.js`.
