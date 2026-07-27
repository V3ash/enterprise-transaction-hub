#!/usr/bin/env bash
set -euo pipefail

readonly version="${1:-1.15.3}"
readonly install_dir="${2:?usage: install_terraform.sh <version> <install-dir>}"
readonly supported_version="1.15.3"
readonly expected_sha256="c3d4b579064745a5f7e918125db23b12ba52a8a7287adb9f32c49d637e02e3bf"

if [[ "${version}" != "${supported_version}" ]]; then
  echo "No reviewed checksum is recorded for Terraform ${version}." >&2
  exit 2
fi

mkdir -p "${install_dir}"
archive="${install_dir}/terraform_${version}_linux_amd64.zip"
curl --fail --silent --show-error --location \
  "https://releases.hashicorp.com/terraform/${version}/terraform_${version}_linux_amd64.zip" \
  --output "${archive}"
echo "${expected_sha256}  ${archive}" | sha256sum --check --status
unzip -q -o "${archive}" -d "${install_dir}"
"${install_dir}/terraform" version
echo "##vso[task.prependpath]${install_dir}"
