# GitHub Pages에 기술 블로그 게시하기

## 어떤 파일을 올리나

GitHub 저장소에는 다른 사람이 실행하고 검증할 수 있도록 Python 코드, 기본 설정 JSON, 테스트, `README.md`, 운전 가이드, 블로그 소스 `docs/`를 올립니다. 텔레그램 토큰과 실제 농장 데이터는 로컬에 보관합니다. 센서·명령·이벤트 파일은 `smartfarm_runtime/`에 생성되며 `.gitignore`에 포함되어 있습니다. 이 프로젝트와 별개인 과제 자료는 게시 범위에서 제외합니다.

## 어떤 순서로 쓰나

1. **문제**에 사용 상황을 적습니다. 이 글에서는 운영자가 자리를 비운 동안 온실이 더워지거나 토양이 마르는 상황을 다룹니다.
2. **설계 결정**에서는 어떤 동작을 자동화하고 어떤 동작에 사람의 승인 절차를 넣었는지 그 이유와 함께 설명합니다.
3. **구현**에서는 함수나 파일의 이름과 실제 데이터 흐름을 보여줍니다. 해당 설명을 이해하는 데 필요한 코드나 표를 고릅니다.
4. **검증**에서는 실행 명령, 입력 조건, 확인 결과를 기록합니다. 모의 테스트에는 모의 환경임을 표시합니다.
5. **남은 작업**에는 실제 장비에서 확인해야 할 항목을 적습니다.

이 저장소의 글은 `docs/_posts/YYYY-MM-DD-english-slug.md`에 작성합니다. 다음과 같이 파일 위쪽에 메타데이터를 적고 그 아래에 Markdown 본문을 씁니다. 블로그 홈의 글 목록은 게시글을 자동으로 불러옵니다. [GitHub Docs의 Jekyll 게시글 작성법](https://docs.github.com/en/pages/setting-up-a-github-pages-site-with-jekyll/adding-content-to-your-github-pages-site-using-jekyll)

```markdown
---
layout: default
title: "내가 해결한 문제를 드러내는 제목"
---

## 문제

## 설계 결정

## 구현

## 검증

## 남은 작업
```

## 저장소에 처음 올리기

GitHub에서 `smartfarm-controller` 같은 이름으로 빈 저장소를 만듭니다. 이 프로젝트처럼 README가 이미 있는 로컬 저장소를 처음 올릴 때는 GitHub에서 초기 README를 추가하는 옵션을 끕니다. 아래의 파일을 스테이징하고 `git diff --cached --name-only`로 업로드 대상을 확인합니다. `OWNER`와 `REPOSITORY`는 실제 GitHub 계정과 저장소 이름으로 바꿉니다. [GitHub Docs의 로컬 코드 업로드 방법](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github?platform=windows)

```powershell
git add .gitignore README.md SMARTFARM.md GITHUB_PAGES.md docs tests
git add project.py llm_chat_llama.py my_tools.py smartfarm.py smartfarm_config.py smartfarm_params.json smartfarm_telegram.py
git diff --cached --name-only
git commit -m "Publish smart farm controller and project blog"
git remote add origin https://github.com/OWNER/REPOSITORY.git
git push -u origin main
```

## 블로그 공개하기

1. GitHub 저장소의 **Settings → Pages**에서 **Deploy from a branch**를 선택합니다.
2. 브랜치로 `main`, 폴더로 `/docs`를 선택하고 **Save**를 누릅니다.
3. 배포 뒤 **Visit site**에서 홈과 첫 글을 확인합니다. 일반적인 프로젝트 사이트 주소는 `https://OWNER.github.io/REPOSITORY/`입니다. 새 글을 `main`에 푸시하면 같은 소스에서 다시 배포됩니다. [GitHub Docs의 Pages 게시 소스 설정](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site) · [GitHub Docs의 Pages 사이트 생성](https://docs.github.com/en/pages/getting-started-with-github-pages/creating-a-github-pages-site)
