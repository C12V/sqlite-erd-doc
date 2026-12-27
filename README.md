# sqlite-erd-doc

CLI e biblioteca em Python 3.13 (apenas stdlib) para inspecionar bancos SQLite em modo somente leitura, auditar problemas estruturais e gerar documentação de schema em Markdown, HTML, Mermaid e SVG.

## Recursos

- Inspeção via `sqlite_master` e PRAGMAs (`table_info`, `foreign_key_list`, `index_list`, `index_info`).
- Suporte a PKs compostas, FKs compostas, FKs auto-referenciadas, views, triggers e contagens opcionais de linhas.
- Escape seguro de identificadores com espaços ou aspas e queries parametrizadas.
- Auditoria estrutural:
  - `missing_pk`: tabela sem chave primária explícita (`error`).
  - `unindexed_fk`: chave estrangeira sem índice de suporte cobrindo suas colunas como prefixo (`warning`).
  - `duplicate_prefix_index`: índice redundante já coberto como prefixo por outro índice completo (`warning`).
- Exportação em `markdown`, `html` (com `html.escape` em todo conteúdo dinâmico), `mermaid`, `svg` e `json`.

## Uso

```bash
# Relatório completo em Markdown
python3 -m sqlite_erd.cli --db app.db --format markdown --counts --output docs/schema.md

# Relatório HTML com SVG vetorial embutido
python3 -m sqlite_erd.cli --db app.db --format html --title "Banco Principal" --output docs/schema.html

# Apenas diagrama Mermaid
python3 -m sqlite_erd.cli --db app.db --format mermaid

# Auditoria para CI (retorna código 2 se houver erro estrutural)
python3 -m sqlite_erd.cli --db app.db --format audit --fail-on error
```

## Exemplo de saída de auditoria

```text
[ERROR] missing_pk (audit_log): Table 'audit_log' has no explicit primary key.
[WARNING] unindexed_fk (users): Foreign key (manager_id) -> users on 'users' has no supporting index.
[WARNING] unindexed_fk (user_roles): Foreign key (role_id) -> roles on 'user_roles' has no supporting index.
[WARNING] duplicate_prefix_index (orders): Index 'idx_orders_user' (user_id) is covered as a prefix by 'idx_orders_user_created' (user_id, created_at).
```

## Exemplo de diagrama Mermaid

```mermaid
erDiagram
    users {
        INTEGER id PK
        TEXT email
        INTEGER manager_id FK
    }
    orders {
        INTEGER id PK
        INTEGER user_id FK
        INTEGER total_cents
        TEXT created_at
    }
    users ||--o{ users : "manager_id"
    users ||--o{ orders : "user_id"
```

## Testes

```bash
python3 -m unittest discover -s tests -v
```

## Licença

MIT (c) 2026 Carlos.
