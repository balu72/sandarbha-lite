# Sandarbha Light Notebooks

These notebooks are copied from the full Sandarbha project and updated to
import the SDK from `src`. The Compose setup loads the ontology before the
API starts. Run them against the local Fuseki dataset; several
notebooks create or modify graph data, so use a separate development dataset.

Included examples:

1. `01_multi_hop_supply_chain_risk.ipynb` — supplier dependencies and risk.
2. `02_reconstructing_the_past.ipynb` — temporal relationship context.
3. `03_cross_border_financial_crime.ipynb` — graph-based transaction context.
4. `04_GDPR_right_to_erasure.ipynb` — data erasure and trace context.
5. `05_clinical_trial_entity_resolution.ipynb` — conflicting entity evidence.

## Run

From the `sandarbha_lite` project root, after completing the setup in the
project README:

```bash
pip install jupyterlab
jupyter lab notebooks/
```

Set `OPENAI_API_KEY` in `.env` for cells that call `sb.reasoning.ask()`.
The notebooks use the configured Fuseki endpoint and may write data to its
dataset.

The AML streaming notebook is intentionally excluded because it depends on
Kafka and the full project's AML pipeline, neither of which is part of
Sandarbha Light.
