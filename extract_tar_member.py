import tarfile, os, sys
src = 'data/ndt_repo.tar.gz'
member = 'NDT-BIN-Database-main/data/bins.csv'
out = 'data/ndt_bins.csv'
try:
    with tarfile.open(src, 'r:gz') as tf:
        for m in tf:
            if m.name == member:
                with tf.extractfile(m) as r, open(out, 'wb') as w:
                    while True:
                        chunk = r.read(1024*1024)
                        if not chunk:
                            break
                        w.write(chunk)
                break
except Exception as e:
    print('error', e)
finally:
    if os.path.exists(out):
        print('size', os.path.getsize(out))
        with open(out, encoding='utf-8') as f:
            n = sum(1 for _ in f)
        print('rows', n-1)
