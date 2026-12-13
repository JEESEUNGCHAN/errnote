---
env_tags: [windows, npm]
---

## 에러

```
npm error code EPERM
npm error syscall mkdir
npm error errno EPERM
```

## 원인

사용자 이름에 한글이 있으면 npm이 캐시 폴더 경로를 잘못 읽어 권한 에러가 날 수 있음. 다른 프로그램이 파일을 쓰고 있을 때도 같은 에러가 남

## 해결

에러에 나온 경로의 한글이 깨져 있으면 npm 캐시를 한글이 없는 폴더로 지정한다. 깨지지 않았으면 그 파일을 쓰는 프로그램을 먼저 닫는다

## 해결 명령

```
npm config set cache C:\Users\Public\npm-cache
```
