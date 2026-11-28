# 기술 블로그 수정과 배포

이 블로그는 [smartfarm-controller](https://github.com/jsk2252366-alt/smartfarm-controller)의 `main` 브랜치에 있는 `docs/`에서 게시된다. 이미 연결되어 있으므로 글을 추가하거나 수정할 때는 파일을 바꾸고 푸시하면 된다. [현재 블로그](https://jsk2252366-alt.github.io/smartfarm-controller/)

## 글을 추가할 때

`docs/_posts/`에 `YYYY-MM-DD-english-slug.md` 형태로 파일을 만든다. 날짜와 파일명은 발행할 글에 맞게 바꾼다. 이 저장소에서 파일 이름의 `english-slug` 부분은 `/posts/english-slug/` 주소가 된다. 날짜와 제목은 글 목록에 자동으로 나온다. [GitHub Docs의 Jekyll 게시글 작성법](https://docs.github.com/en/pages/setting-up-a-github-pages-site-with-jekyll/adding-content-to-your-github-pages-site-using-jekyll)

```markdown
---
layout: default
title: "관수 승인 버튼을 늦게 누르면 어떻게 될까"
---

## 재현한 상황

## 코드가 판단하는 순서

## 실행 결과

## 장비에서 남은 확인
```

글 하나에 판단 하나를 잡으면 쓰기가 쉽다. 예를 들어 관수 승인 글이라면 “버튼을 누르면 펌프를 켠다”에서 한 걸음 더 들어간다. 버튼이 생성됐을 때의 토양 수분, 누르는 동안 바뀐 값, 다시 실행한 명령과 실제로 남은 이벤트를 적으면 다른 사람도 결과를 따라가 볼 수 있다. 테스트에서 센서값을 넣은 구간과 실제 장비에서 재 본 구간은 결과를 적는 곳에 각각 표시한다.

이미 발행한 글은 본문이나 제목을 고쳐도 된다. 파일 이름의 주소 부분을 바꾸면 기존 글 링크도 바뀌므로 첫 글을 수정할 때는 현재 파일명으로 편집하면 된다.

## 이 저장소에서 푸시할 때

아래는 기존 첫 글만 바꿨을 때의 명령이다. 새 글이라면 `git add` 뒤 경로를 새 파일명으로 바꾼다.

```powershell
git status --short
git add docs/_posts/2026-11-28-smartfarm-operator-approval.md
git diff --cached
git commit -m "Update smart farm development note"
git push origin main
```

첫 커밋에서 작성자 설정을 묻는다면 GitHub의 이메일 설정에서 계정의 `noreply` 주소를 확인한 뒤 `git config user.name`과 `git config user.email`을 저장소에서 설정한다. GitHub 웹에서 파일을 열어 수정하고 커밋하는 방법도 있다. [GitHub의 커밋 이메일 설정](https://docs.github.com/en/account-and-profile/how-tos/email-preferences/setting-your-commit-email-address)

푸시 뒤 [Actions의 배포 기록](https://github.com/jsk2252366-alt/smartfarm-controller/actions)에서 최근 `pages build and deployment`가 끝났는지 보고, 글 목록과 본문을 연다. 글이 목록에 없다면 파일 경로, 맨 위 `---` 두 줄과 그 사이의 제목, 파일에 적은 날짜를 먼저 확인한다.

## 다른 저장소에 처음 연결할 때

GitHub에 빈 저장소를 만들고 로컬 프로젝트의 첫 커밋을 `main`으로 푸시한다. GitHub가 초기 README를 함께 만들면 기존 로컬 커밋과 별도의 이력이 생기므로 빈 상태에서 시작한다. 현재 프로젝트는 이미 `origin`이 등록되어 있다. 새 저장소에서 Git을 연결하는 순서는 [GitHub의 로컬 코드 업로드 문서](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github?platform=windows)에 있다.

저장소의 **Settings → Pages**에서 **Deploy from a branch**, **main**, **/docs**를 선택하고 저장한다. GitHub가 `docs/index.md`를 홈으로 빌드한다. 배포 뒤 **Visit site**로 열린 주소를 확인한다. [GitHub의 Pages 게시 소스 설정](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)

저장소에는 코드, 기본 설정, 테스트, 공개 문서를 올린다. 텔레그램 토큰과 채팅 ID, 실제 농장 기록은 사용하는 환경에 보관한다. 이 프로젝트의 센서·명령·이벤트 파일이 생기는 `smartfarm_runtime/`은 Git에서 무시한다.
