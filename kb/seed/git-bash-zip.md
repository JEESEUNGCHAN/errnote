---
env_tags: [windows, git-bash]
---

## 에러

```
/usr/bin/bash: line 1: zip: command not found
```

## 원인

Windows의 Git Bash에는 zip 명령이 들어 있지 않음

## 해결

zip을 설치하지 않고 파이썬 zipfile로 묶는다

## 해결 명령

```
python -m zipfile -c 결과.zip 파일 폴더
```
