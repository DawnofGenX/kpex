#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Run from the source checkout with the same Python environment as KPEX.
set -eu
umask 077
if [ "$#" -ne 3 ]; then
    echo "Usage: $0 SUBSTRATE_RESULTS_TAR_GZ FRINGE_RESULTS_TAR_GZ NEW_DIRECTORY" >&2
    exit 2
fi
: "${KPEX_CALIBRATION_ARCHIVES:?Set the path to the original study archives}"
study_root=calibration/sky130A/nominal/magic-compatible
review=$study_root/combined-review
substrate=$study_root/substrate/evidence/palace-grounded-rectangles
batch=$1
fringe_batch=$2
out=$3
mkdir "$out"
available=$(df -Pk "$out" | awk 'END {print $4}')
case "$available" in
    ''|*[!0-9]*) echo 'Cannot verify free space' >&2; exit 1 ;;
esac
if [ "$available" -lt 12582912 ]; then
    echo 'Keep at least 12 GiB free before unpacking the full studies' >&2
    exit 1
fi

# Check the full substrate return independently of the original archive set.
digest=$(shasum -a 256 < "$batch")
if [ "${digest%% *}" != 179446d6a4901a53ee938bd88391e36d578386e90c6d88739f1c828c5ae14595 ]; then
    echo 'Unexpected substrate batch digest' >&2
    exit 1
fi
(cd "$substrate" && shasum -a 256 -c SHA256SUMS)
fringe=$study_root/fringe/evidence/palace-common-reference
digest=$(shasum -a 256 < "$fringe_batch")
if [ "${digest%% *}" != 24a81f2abedea9f8d9acd3fe8d8f2dd163d50f108be9be893ed39a67cc6b9d25 ]; then
    echo 'Unexpected fringe batch digest' >&2
    exit 1
fi
(cd "$fringe" && shasum -a 256 -c SHA256SUMS)
# Check each required archive against the trusted list in this checkout.
unpack() {
    name=$1.tar.xz
    receipt=$(awk -v name="$name" '$2 == name' "$study_root/full-archives.sha256")
    printf '%s\n' "$receipt" | (cd "$KPEX_CALIBRATION_ARCHIVES" && shasum -a 256 -c -)
    tar -xf "$KPEX_CALIBRATION_ARCHIVES/$name" -C "$2"
}

mkdir "$out/overlap" "$out/sidewall"
for group in palace-28um palace-common-mesh; do
    unpack "sky130-overlap--$group--collections" "$out/overlap"
done
for group in mesh-and-solver margin padding; do
    unpack "sky130-overlap--palace-grounded-rectangles--$group" "$out/overlap"
done
overlap=$study_root/overlap/evidence/palace-grounded-rectangles
(cd "$overlap" && shasum -a 256 -c SHA256SUMS > /dev/null)
cp "$overlap/study.pb.json" "$overlap/qualification.pb.json" "$overlap/fit-overlap.pb.json" "$out/overlap/"

for group in mesh solver domain; do
    unpack "sky130-sidewall--fastercap-full-study--$group" "$out/sidewall"
done
sidewall=$study_root/sidewall/evidence/fastercap-full-study
(cd "$sidewall" && shasum -a 256 -c SHA256SUMS > /dev/null)
cp -R "$sidewall/study.pb.json" "$sidewall/qualification" "$sidewall/fit" "$out/sidewall/"

# Only completed collections enter the study. Ignore all attempts, even if
# a worker wrote a collection before the supervisor stopped it.
tar -xf "$fringe_batch" -C "$out" results/fringe/evidence/completed
mv "$out/results/fringe/evidence" "$out/fringe"
# Keep the original task IDs. Only the common 144 measurements enter the fit.
tar -xf "$fringe/native.tar.xz" -C "$out" fringe/study-144.pb.json \
    fringe/qualification/qualification.pb.json fringe/refitted/fit-fringe.pb.json
tar -xf "$batch" -C "$out" results/narrow/evidence/completed results/wide/evidence/completed
for size in narrow wide; do
    study=$out/$size
    mv "$out/results/$size/evidence" "$study"
    for report in study qualification fit-substrate; do
        tar -xOf "$substrate/native.tar.xz" "$size/$report.pb.json" > "$study/$report.pb.json"
    done
    cp "$review/candidate-specification.pb.json" "$study/"
    python -m kpex calibrate export-candidate \
        --base-catalog kpex_protobuf/tech/sky130A/catalog.pb.json \
        --specification "$study/candidate-specification.pb.json" \
        --out-dir "$study/export"
    python -m tests.rcx25.plate_displacement_review "$study/export/review" "$study/displacement.md"
done

# Rejected fits change the evidence, but only the accepted overlap contributes
# coefficients and provenance to the common review scenario.
for artifact in export/review/catalog.pb.json export/review/capacitance/calibration-candidate.pb.json displacement.md; do
    cmp "$out/narrow/$artifact" "$out/wide/$artifact"
done
KPEX_COMBINED_REVIEW="$out" python -m pytest -q tests/calibration/combined_review_test.py
echo "Review both candidate.pb.json reports under $out/{narrow,wide}/export/review/"
