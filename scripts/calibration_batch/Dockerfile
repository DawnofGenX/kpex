# Pinned multi-platform index, including Linux amd64 and arm64.
FROM hpretl/iic-osic-tools@sha256:bc8a36ad88a3c9a8edf24cb4fa97141aaa570e1243be50b28eb90f980498e380

# Isolate the installed wheels from the image's legacy KLayout packages.
# Use the image's Gmsh binding on both architectures. The Linux PyPI
# wheel for Gmsh 4.15.2 is only available for x86_64.
USER 0:0
ENV PATH="/opt/kpex/bin:/foss/tools/rftoolkit/bin:$PATH" \
    PYTHONPATH="" PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
COPY wheels/ /opt/wheels/
RUN /usr/bin/python3 -m venv /opt/kpex \
    && site=$(python -c 'import sysconfig; print(sysconfig.get_path("purelib"))') \
    && ln -s /usr/lib/python3/dist-packages/gmsh.py /usr/lib/python3/dist-packages/gmsh-*.dist-info "$site/" \
    && python -m pip install --no-cache-dir --only-binary=:all: \
        klayout==0.30.14 protobuf==6.33.5 numpy==2.4.2 scipy==1.18.1 \
        /opt/wheels/*.whl \
    && python -m pip check \
    && set -- /foss/tools/palace/bin/palace-*.bin && test "$#" -eq 1 && test -x "$1" \
    && ln -s "$1" /opt/kpex/bin/palace \
    && python -c 'import gmsh, klayout.db, klayout_pex_plugins.gmsh; gmsh.isInitialized()' \
    && python -c 'import kpex.calibration.batch, kpex.calibration.batch_workflow' \
    && python -c 'from kpex.calibration.backend import calibration_backend; calibration_backend("palace")' \
    && palace --version && FasterCap -bv

# Supply an NSS identity for the host UID using the private /tmp mount.
USER 1000:1000
WORKDIR /tmp
ENV HOME=/tmp MPLCONFIGDIR=/tmp/matplotlib IIC_OSIC_TOOLS_QUIET=1 \
    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
ENTRYPOINT ["/bin/bash", "-c", "source /dockerstartup/scripts/generate_container_user.sh && exec python -m kpex.calibration.batch \"$@\"", "batch"]
