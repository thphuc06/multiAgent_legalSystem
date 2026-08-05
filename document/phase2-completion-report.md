# Phase 2 completion report — 2026-07-27

## Kết luận

Phase 2 đạt `TECHNICAL_PASS` trên corpus cố định 146 văn bản. Đây là kết quả
kỹ thuật deterministic và regression theo Codex-assisted gold, chưa phải legal
accuracy độc lập.

## Artefact và số liệu

- 206 node `KhaiNiem`.
- 4.550 relation edge:
  - `SUA_DOI`: 296
  - `BAI_BO`: 154
  - `THAY_THE`: 6
  - `HUONG_DAN`: 100
  - `DAN_CHIEU`: 3.747
  - `DINH_NGHIA`: 247
- 11.154 candidate; 4.759 unresolved reference nằm ngoài graph.
- 17 `CHUYEN_TIEP` candidate, không có `CHUYEN_TIEP` edge.
- 577/577 dòng sampled audit đã có quyết định:
  - 200 `DAN_CHIEU` candidate trên hơn 30 văn bản;
  - 100 probability-sampled sentence;
  - 30 positive và 30 hard negative cho mỗi relation khi pool hỗ trợ;
  - `THAY_THE` exhaust ở 7 reviewed positive candidate (gộp còn 6 semantic edge).
- Gold manifest: 45 văn bản, 15/domain, 27 dev/18 test, gồm 8/8 core.
- Gold file: 3.205 record; SHA-256
  `0598dc514ed99caed4db947bf7940973f8e8ef14f31df2b935649c31640bd089`.
- Full deterministic output hash:
  `79d2eba6db27f8b68f733be94591ed7bb5b46cb72d5a137e4988c1ec4fb305f5`.

## Gate

- NetworkX combined hierarchy/relation integrity: PASS.
- 0 dangling edge, duplicate semantic edge, endpoint violation hoặc evidence
  span lệch raw.
- 100% edge có source/rule/review provenance; temporal dates đều null và
  `temporal_status=unverified`.
- 100% `KhaiNiem` có incoming `DINH_NGHIA`.
- Phase 1 hierarchy hash không đổi.
- Không có `NĐ168 -[:THAY_THE]-> NĐ100` toàn văn.
- Offline full rerun: content hash MATCH.
- Dev, test và all validation: `TECHNICAL_PASS`.
- `THAY_THE`: `INCONCLUSIVE` vì gold chỉ có 2 positive, dưới minimum power 20.
  Điều này không làm fail phase theo contract đã khóa.

Precision/recall 1,0 trong report hiện tại chỉ chứng minh output lặp lại đúng
Codex-assisted frozen gold. Reviewer pháp lý độc lập có thể thay nhãn mà giữ
nguyên test manifest; trước checkpoint đó không được dùng các số này để tuyên
bố accuracy pháp lý.

## Reproduce offline

```powershell
$env:HF_HUB_OFFLINE = "1"
$env:HF_DATASETS_OFFLINE = "1"

uv run python poc/scripts/05_build_relations.py --stage audit
uv run python poc/scripts/05_build_relations.py --stage full `
  --import-review poc/reviews/relation_review_codex_assisted.yaml
uv run python poc/scripts/05_build_relations.py --stage full `
  --import-review poc/reviews/relation_review_codex_assisted.yaml

uv run python poc/scripts/06_validate_relations.py --split dev
uv run python poc/scripts/06_validate_relations.py --split test
uv run python poc/scripts/06_validate_relations.py --split all
```

Generated artefacts are under `build/poc/relations/`. Committed rule, alias,
review, and gold artefacts are under `poc/config/`, `poc/reviews/`, and
`poc/gold/`.
