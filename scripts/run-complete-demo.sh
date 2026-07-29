#!/usr/bin/env bash
# Deterministic fairscape-cli simple-computation demo
# Mirrors: https://fairscape.github.io/fairscape-cli/workflows/complete-demo/
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WS="${FAIRSCAPE_WORKSPACE:-$ROOT/backend/workspace}"
mkdir -p "$WS"
cd "$WS"

echo "Workspace: $WS"

if [[ "${RESET:-1}" == "1" ]]; then
  rm -rf simple-computation
fi

mkdir -p ./simple-computation

python3 - <<'PY'
import pandas as pd
from pathlib import Path
Path("./simple-computation").mkdir(parents=True, exist_ok=True)
pd.DataFrame({
    "value1": [10, 20, 30, 40, 50],
    "value2": [5, 15, 25, 35, 45],
}).to_csv("./simple-computation/input.csv", index=False)
print("Wrote input.csv")
PY

cat > ./simple-computation/software.py << 'EOF'
import pandas as pd
import sys

def process_data(input_file, output_file):
    data = pd.read_csv(input_file)
    data['sum'] = data['value1'] + data['value2']
    data['product'] = data['value1'] * data['value2']
    data.to_csv(output_file, index=False)
    print(f"Processing complete. Results saved to {output_file}")

if __name__ == "__main__":
    if len(sys.argv) >= 3:
        process_data(sys.argv[1], sys.argv[2])
    else:
        print("Usage: python software.py input.csv output.csv")
EOF

fairscape-cli rocrate create \
  --name 'Simple Computation Example' \
  --organization-name 'Example Organization' \
  --project-name 'Data Processing Demo' \
  --date-published '2025-04-16' \
  --description 'A simple demonstration of data processing in an RO-Crate' \
  --keywords 'computation,demo,rocrate' \
  './simple-computation'

INPUT_GUID=$(fairscape-cli rocrate register dataset \
  './simple-computation' \
  --name 'Input Dataset' \
  --author 'Example Author' \
  --version '1.0' \
  --date-published '2025-04-16' \
  --description 'Input data for computation example' \
  --keywords 'data,input' \
  --data-format 'csv' \
  --filepath './input.csv')
echo "INPUT_GUID=$INPUT_GUID"

SOFTWARE_GUID=$(fairscape-cli rocrate register software \
  './simple-computation' \
  --name 'Data Processing Software' \
  --author 'Example Developer' \
  --version '1.0' \
  --description 'Software that computes sum and product of two columns' \
  --keywords 'software,processing' \
  --file-format 'py' \
  --filepath './software.py' \
  --date-modified '2025-04-16')
echo "SOFTWARE_GUID=$SOFTWARE_GUID"

fairscape-cli schema create-tabular \
  --name 'Input Dataset Schema' \
  --description 'Schema for the input data used in the computation example' \
  --separator ',' \
  './simple-computation/input_schema.json'

fairscape-cli schema add-property integer \
  --name 'value1' --index 0 --description 'Column value1' \
  './simple-computation/input_schema.json'

fairscape-cli schema add-property integer \
  --name 'value2' --index 1 --description 'Column value2' \
  './simple-computation/input_schema.json'

fairscape-cli schema add-to-crate \
  './simple-computation' \
  './simple-computation/input_schema.json'

fairscape-cli schema validate \
  --schema './simple-computation/input_schema.json' \
  --data './simple-computation/input.csv'

python3 ./simple-computation/software.py \
  ./simple-computation/input.csv \
  ./simple-computation/output.csv

COMPUTATION_GUID=$(fairscape-cli rocrate register computation \
  './simple-computation' \
  --name 'Data Processing Computation' \
  --run-by 'Example Researcher' \
  --date-created '2025-04-16' \
  --description 'Computation that generates sum and product of input values' \
  --keywords 'computation,processing' \
  --used-software "$SOFTWARE_GUID" \
  --used-dataset "$INPUT_GUID" \
  --command 'python software.py input.csv output.csv')
echo "COMPUTATION_GUID=$COMPUTATION_GUID"

OUTPUT_GUID=$(fairscape-cli rocrate register dataset \
  './simple-computation' \
  --name 'Output Dataset' \
  --author 'Example Author' \
  --version '1.0' \
  --date-published '2025-04-16' \
  --description 'Output data from computation example' \
  --keywords 'data,output' \
  --data-format 'csv' \
  --filepath './output.csv' \
  --generated-by "$COMPUTATION_GUID")
echo "OUTPUT_GUID=$OUTPUT_GUID"

fairscape-cli schema infer \
  --name 'Output Dataset Schema' \
  --description 'Schema for the output data used in the computation example' \
  --rocrate-path './simple-computation' \
  './simple-computation/output.csv' \
  './simple-computation/output_schema.json'

fairscape-cli schema validate \
  --schema './simple-computation/output_schema.json' \
  --data './simple-computation/output.csv'

fairscape-cli build subcrate './simple-computation'

echo "Done. Artifacts in $WS/simple-computation"
ls -la ./simple-computation
