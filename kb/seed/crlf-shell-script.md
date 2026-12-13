---
env_tags: [git-bash, linux]
---

## 에러

```
run.sh: line 2: $'\r': command not found

/usr/bin/env: ‘bash\r’: No such file or directory
```

## 원인

Windows에서 저장한 셸 스크립트의 줄바꿈이 CRLF라 리눅스 셸이 \r을 명령으로 읽음

## 해결

스크립트의 줄바꿈을 LF로 바꾸고, .gitattributes에 "*.sh text eol=lf"를 적어 다시 바뀌지 않게 한다

## 해결 명령

```
sed -i 's/\r$//' 스크립트.sh
```
