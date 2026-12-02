# AIB · Infraestrutura Brasileira (protótipo Django)

App mobile-first para o cidadão reportar problemas urbanos com foto e GPS.

## Rodando

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py makemigrations core
python manage.py migrate
python manage.py createsuperuser                        # opcional (acesso ao /admin)
python manage.py runserver
python manage.py test                                   # opcional
```

Abra <http://localhost:8000/> (`localhost` é considerado contexto seguro, então a câmera funciona).

> **Câmera no celular:** `getUserMedia` e geolocalização só funcionam em HTTPS ou `localhost`.
> Para testar no aparelho, use um túnel HTTPS (ex.: ngrok/cloudflared) apontando para a porta 8000.

## Fluxo

| Rota | Tela |
|---|---|
| `/entrar/` | Tela 1: Gov.br (simulado), criar conta (CPF, e-mail, senha) e "Já tenho conta" |
| `/verificar/` | 2FA simulado: código de 6 dígitos enviado por e-mail (console do servidor; em demo aparece na tela) |
| `/` | Tela 2: dashboard com Minhas Solicitações e "O bairro está mudando" |
| `/reportar/` | Tela 3: câmera ao vivo + GPS, sem upload de galeria |
| `/reportar/revisar/` | Tela 4: revisão, categoria, observação e envio |
| `/mapa/` | Mapa (Leaflet/OpenStreetMap) com filtros Aguardando/Concluídas e detalhe; sem dados pessoais |
| `/transparencia/` | Números agregados por situação e categoria, e taxa de resolução |
| `/assistente/` | Assistente virtual: escolha uma cidade/região (exemplo: regiões do DF) e receba mensagens (resumo, problemas, melhorias, como reportar). Regras + dados do AIB, sem IA externa; cadastro em `core/assistente_virtual.py` |
| `POST /localizacao/` | Salva estado, cidade e bairro do perfil (botão de localização no topo do dashboard) |
| `/perfil/` | Dados da conta (CPF mascarado), resumo das suas solicitações e botão Sair |

## Como funciona

- **Models** (`core/models.py`): `Solicitacao` (categoria, descrição, foto, lat/lng, status, usuário, `capturada_em`, `foto_depois`) e `PerfilCidadao` (CPF + verificação 2FA).
- **Anti-galeria**: não existe `<input type="file">`; a imagem vem de um frame do `<video>` desenhado em `<canvas>`. A foto passa da câmera para a revisão via `sessionStorage` (base64) e é enviada no POST.
- **Validação no servidor** (`core/views.py`): decodifica e reencoda a imagem com Pillow, confere coordenadas, exige que o horário de captura tenha no máximo 30 min (`AIB_FOTO_IDADE_MAXIMA_MIN`) e valida a categoria.
- **Limite honesto**: um cliente malicioso ainda pode forjar o POST. Impedir isso de verdade exige atestação do dispositivo/app nativo; aqui é uma barreira de interface + checagens básicas.
- Para mostrar um caso em "O bairro está mudando", marque uma solicitação como *Resolvido* no `/admin` e envie a `foto_depois`.

## Simulações a trocar em produção

- Botão **Entrar com Gov.br**: hoje cria/entra com um usuário de demonstração; substituir por OAuth2 do login único gov.br.
- **2FA**: e-mail via backend de console; configurar SMTP real e remover `AIB_DEMO_MOSTRAR_CODIGO`.
- `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS` em `settings.py` são só de desenvolvimento.
- **Votos** ("Realmente resolvido?"): model `Voto`, um por usuário e solicitação, só em solicitações *Resolvido*. Tocar no outro botão troca o voto; tocar de novo no mesmo remove. Rota `POST /solicitacoes/<id>/votar/`. Falta a busca por bairro da imagem 5.

## Seletor de local (estado, cidade, bairro)

- **CEP:** digite (ou cole) o CEP no topo do diálogo; ao completar 8 dígitos o app consulta o [ViaCEP](https://viacep.com.br) no navegador e preenche estado, cidade e bairro, que continuam editáveis. O CEP em si não é enviado nem salvo. Em CEPs de cidades pequenas o ViaCEP pode não trazer bairro; nesse caso preencha à mão. Em Brasília o bairro vem do ViaCEP (ex.: "Taguatinga Centro"), não necessariamente igual à região administrativa.
- Toque no local do topo do dashboard. **Estado**: lista fixa das 27 UFs. **Cidade**: sugestões da API pública do IBGE, carregadas no navegador (se falhar, dá para digitar). **Bairro**: texto livre; no DF as sugestões são as regiões administrativas.
- Fica salvo no `PerfilCidadao` (`estado`, `cidade`, `bairro`) e o Assistente já abre na região correspondente.
- Como o model ganhou campos, rode `python manage.py makemigrations core` e `python manage.py migrate`.
