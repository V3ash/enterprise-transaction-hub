#!/usr/bin/env bash
set -euo pipefail

readonly version="${1:-0.299.1}"
readonly install_dir="${2:?usage: install_databricks_cli.sh <version> <install-dir>}"
readonly supported_version="0.299.1"
readonly expected_sha256="1883b83fe3b85854add7b1a922d43e0daa07d4dd03bad2abffab76d8d533c2ac"

if [[ "${version}" != "${supported_version}" ]]; then
  echo "No reviewed checksum is recorded for Databricks CLI ${version}." >&2
  exit 2
fi

mkdir -p "${install_dir}"
archive="${install_dir}/databricks_cli_${version}_linux_amd64.zip"
curl --fail --silent --show-error --location \
  "https://github.com/databricks/cli/releases/download/v${version}/databricks_cli_${version}_linux_amd64.zip" \
  --output "${archive}"
echo "${expected_sha256}  ${archive}" | sha256sum --check --status
unzip -q -o "${archive}" -d "${install_dir}"
"${install_dir}/databricks" version
echo "##vso[task.prependpath]${install_dir}"
