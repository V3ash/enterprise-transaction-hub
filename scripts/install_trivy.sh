#!/usr/bin/env bash
set -euo pipefail

readonly version="${1:-0.70.0}"
readonly install_dir="${2:?usage: install_trivy.sh <version> <install-dir>}"
readonly supported_version="0.70.0"
readonly expected_sha256="8b4376d5d6befe5c24d503f10ff136d9e0c49f9127a4279fd110b727929a5aa9"

if [[ "${version}" != "${supported_version}" ]]; then
  echo "No reviewed checksum is recorded for Trivy ${version}." >&2
  exit 2
fi

mkdir -p "${install_dir}"
archive="${install_dir}/trivy_${version}_Linux-64bit.tar.gz"
curl --fail --silent --show-error --location \
  "https://github.com/aquasecurity/trivy/releases/download/v${version}/trivy_${version}_Linux-64bit.tar.gz" \
  --output "${archive}"
echo "${expected_sha256}  ${archive}" | sha256sum --check --status
tar -xzf "${archive}" -C "${install_dir}" trivy
"${install_dir}/trivy" --version
echo "##vso[task.prependpath]${install_dir}"
