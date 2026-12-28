FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
RUN rm -rf /usr/local/lib/python3.13/ensurepip /usr/local/lib/python3.13/site-packages/pip* /usr/local/bin/pip*
COPY libs/ /usr/local/lib/python3.13/site-packages/
COPY worker.py /worker.py
ENV OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 POLARS_MAX_THREADS=2 HOME=/nonexistent MPLCONFIGDIR=/tmp
USER 65534:65534
ENTRYPOINT ["timeout","-s","KILL","60","python","-I","-B","-u","/worker.py"]
