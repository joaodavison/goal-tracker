import { createClient } from "https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2/+esm";
import { SUPABASE_PUBLISHABLE_KEY, SUPABASE_URL } from "./supabase-config.js";

const app = document.querySelector("#app");
const siteHeader = document.querySelector(".site-header");
const navigation = document.querySelector("#main-navigation");
const notificationArea = document.querySelector("#notification-area");
const profileLink = document.querySelector("#profile-link");
const avatars = Array.from({ length: 33 }, (_, index) => `avatar-${index + 1}.svg`);
const goalStatuses = ["Não realizado", "Realizado"];
const stepStatuses = ["Não iniciado", "Em andamento", "Feito"];
const reactions = ["❤️", "👍"];
const state = {
  client: null,
  session: null,
  profile: null,
  data: null,
  notice: "",
  busy: false,
  recoveryMode: false,
  notifications: [],
  unreadNotificationCount: 0,
  notificationsOpen: false,
  notificationError: "",
};
let notificationPollingTimer = null;

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[character]);
}

function formatNotificationTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" }).format(date);
}

function renderNotificationArea() {
  const unreadCount = state.unreadNotificationCount;
  const notificationItems = state.notifications.map((notification) => `
    <li class="notification-item${notification.read_at ? "" : " unread"}">
      <p>${escapeHtml(notification.message)}</p>
      <time datetime="${escapeHtml(notification.created_at)}">${escapeHtml(formatNotificationTime(notification.created_at))}</time>
    </li>`).join("");
  const emptyMessage = state.notificationError ? "" : '<li class="notification-empty">Você não tem notificações.</li>';

  notificationArea.innerHTML = `
    <button type="button" class="notification-button" data-action="toggle-notifications" aria-label="Notificações${unreadCount ? `, ${unreadCount} não lidas` : ""}" aria-expanded="${state.notificationsOpen}" aria-controls="notification-panel" title="Notificações">
      <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"></path><path d="M10 21h4"></path></svg>
      ${unreadCount ? `<span class="notification-badge" aria-hidden="true">${unreadCount > 99 ? "99+" : unreadCount}</span>` : ""}
    </button>
    <section id="notification-panel" class="notification-panel" aria-label="Lista de notificações" ${state.notificationsOpen ? "" : "hidden"}>
      <h2>Notificações</h2>
      ${state.notificationError ? `<p class="notification-error" role="alert">Não foi possível carregar as notificações: ${escapeHtml(state.notificationError)}</p>` : ""}
      <ul class="notification-list">${notificationItems || emptyMessage}</ul>
    </section>`;
}

function passwordRecoveryPage() {
  return `
    <section class="login-panel">
      <p class="eyebrow">Segurança</p>
      <h1>Redefinir senha</h1>
      ${noticeMarkup()}
      <form class="stack-form" data-form="update-password">
        <label>Nova senha<input name="password" type="password" autocomplete="new-password" minlength="8" required></label>
        <label>Confirme a nova senha<input name="password-confirm" type="password" autocomplete="new-password" minlength="8" required></label>
        <button type="submit">Salvar nova senha</button>
      </form>
    </section>`;
}

function setNotice(message = "", isError = false) {
  state.notice = message;
  state.noticeIsError = isError;
}

function noticeMarkup() {
  if (!state.notice) return "";
  return `<p class="${state.noticeIsError ? "form-error" : "form-notice"}" role="${state.noticeIsError ? "alert" : "status"}">${escapeHtml(state.notice)}</p>`;
}

function pageHeading(eyebrow, title, description) {
  return `<section class="page-heading"><p class="eyebrow">${escapeHtml(eyebrow)}</p><h1>${escapeHtml(title)}</h1><p class="muted">${escapeHtml(description)}</p></section>`;
}

function selectedOptions(values, selected) {
  return values.map((value) => (
    `<option value="${escapeHtml(value)}" ${value === selected ? "selected" : ""}>${escapeHtml(value)}</option>`
  )).join("");
}

function avatarChoices(selected) {
  return `<fieldset class="avatar-fieldset"><legend>Escolha seu avatar</legend><div class="avatar-grid">${avatars.map((avatar, index) => `
    <label class="avatar-choice">
      <input type="radio" name="avatar" value="${avatar}" ${avatar === selected ? "checked" : ""} required>
      <img src="/avatars/${avatar}" alt="Avatar ${index + 1}">
    </label>`).join("")}</div></fieldset>`;
}

function updateHeader() {
  const isLoggedIn = Boolean(state.session);
  const hasProfile = Boolean(state.profile);
  siteHeader.classList.toggle("has-notifications", hasProfile);
  navigation.hidden = false;
  profileLink.hidden = !hasProfile;
  notificationArea.hidden = !hasProfile;
  if (hasProfile) renderNotificationArea();
  else notificationArea.innerHTML = "";
  if (!isLoggedIn) {
    navigation.innerHTML = `<a href="#/boas-metas">Boas metas</a><a href="#/">Entrar</a>`;
    return;
  }
  if (!hasProfile) {
    navigation.innerHTML = `<a href="#/perfil">Meu perfil</a><a href="#/boas-metas">Boas metas</a><button type="button" class="logout" data-action="logout">Sair</button>`;
    return;
  }
  navigation.innerHTML = `
    <a href="#/gerenciamento">Gerenciamento</a>
    <a href="#/visualizacao">Visualização</a>
    <a href="#/resultados">Resultados</a>
    <a href="#/boas-metas">Boas metas</a>
    <button type="button" class="logout" data-action="logout">Sair</button>`;
  profileLink.innerHTML = `<img src="/avatars/${escapeHtml(state.profile.avatar)}" alt="Avatar de ${escapeHtml(state.profile.username)}">`;
}

function renderError(message) {
  updateHeader();
  app.innerHTML = `${noticeMarkup()}<section class="empty-state"><h1>Não foi possível carregar esta página</h1><p>${escapeHtml(message)}</p><button type="button" data-action="reload">Tentar novamente</button></section>`;
}

function currentRoute() {
  if (!window.location.hash.startsWith("#/")) return "/";
  const path = window.location.hash.slice(2).split("?")[0].replace(/\/+$/, "");
  return path ? `/${path}` : "/";
}

function go(route) {
  const next = `#${route}`;
  if (window.location.hash === next) {
    void renderRoute();
  } else {
    window.location.hash = next;
  }
}

function loginPage() {
  return `
    <section class="login-panel">
      <p class="eyebrow">Bem-vindo</p>
      <h1>Defina seus objetivos.</h1>
      <p class="muted">Entre na sua conta para acompanhar metas e celebrar conquistas.</p>
      ${noticeMarkup()}
      <form class="stack-form" data-form="login">
        <label>Email<input name="email" type="email" autocomplete="email" maxlength="254" required></label>
        <label>Senha<input name="password" type="password" autocomplete="current-password" minlength="8" required></label>
        <button type="submit">Entrar</button>
      </form>
      <button type="button" class="quiet-button" data-action="reset-password">Esqueci minha senha</button>
      <details class="signup-details">
        <summary>Criar uma conta</summary>
        <form class="stack-form" data-form="signup">
          <label>Email<input name="email" type="email" autocomplete="email" maxlength="254" required></label>
          <label>Senha<input name="password" type="password" autocomplete="new-password" minlength="8" required></label>
          <button type="submit">Criar conta</button>
        </form>
      </details>
      <a class="quiet-link" href="#/boas-metas">Como criar boas metas</a>
    </section>`;
}

function profilePage() {
  const profile = state.profile;
  const title = profile ? "Meu perfil" : "Concluir cadastro";
  const text = profile
    ? "Atualize seus dados e escolha um avatar."
    : "Sua conta foi autenticada. Crie um perfil novo ou peça ao administrador para vincular seu username antigo.";
  return `
    ${pageHeading("Conta", title, text)}
    ${noticeMarkup()}
    ${!profile ? `<section class="card"><p>Para vincular um perfil existente, envie ao administrador este ID da conta Supabase:</p><code>${escapeHtml(state.session.user.id)}</code><p class="muted">Perfis antigos não são associados automaticamente; o administrador fará a vinculação após verificar sua identidade.</p></section>` : ""}
    <form class="card profile-form" data-form="${profile ? "update-profile" : "create-profile"}">
      ${profile
        ? `<label for="profile-username">Username</label><input id="profile-username" value="${escapeHtml(profile.username)}" disabled>`
        : `<label for="profile-username">Username</label><input id="profile-username" name="username" maxlength="50" autocomplete="username" required>`}
      <label for="profile-age">Idade</label>
      <input id="profile-age" name="age" type="number" min="0" max="120" value="${profile ? escapeHtml(profile.age ?? 0) : ""}" required>
      ${avatarChoices(profile?.avatar ?? avatars[0])}
      <button type="submit">Salvar perfil</button>
      ${profile ? `<button type="button" class="quiet-button" data-action="profile-cancel">Cancelar</button>` : ""}
    </form>`;
}

function publicGoalChoices(selected = []) {
  const selectedSet = new Set(selected);
  return `<fieldset class="coowner-fieldset">
    <legend>Compartilhar com</legend>
    <p class="muted">Disponível somente para metas públicas. Co-proprietários podem editar e excluir a meta.</p>
    <div class="coowner-list">${(state.data?.users ?? [])
      .filter((user) => user.username !== state.profile.username)
      .map((user) => `<label><input type="checkbox" name="coowners" value="${escapeHtml(user.username)}" ${selectedSet.has(user.username) ? "checked" : ""}><span>${escapeHtml(user.username)}</span></label>`)
      .join("") || '<p class="muted">Cadastre outros usuários para compartilhar metas.</p>'}
    </div>
  </fieldset>`;
}

function goalForm(goal = null) {
  const selectedOwners = goal
    ? state.data.goalOwners.filter((owner) => owner.goal_id === goal.id && owner.username !== state.profile.username && owner.username !== goal.owner).map((owner) => owner.username)
    : [];
  return `
    <form class="goal-form ${goal ? "edit-goal-form" : ""}" data-form="${goal ? "update-goal" : "create-goal"}" ${goal ? `data-id="${goal.id}"` : ""}>
      <label class="goal-title">Título<input name="title" value="${escapeHtml(goal?.title ?? "")}" required maxlength="200"></label>
      <label class="goal-description">Descrição<textarea name="description" rows="3" maxlength="2000">${escapeHtml(goal?.description ?? "")}</textarea></label>
      <label>Ano<input name="year" type="number" min="1" max="9999" value="${escapeHtml(goal?.year ?? new Date().getFullYear())}" required></label>
      <label>Pontuação<input name="score" type="number" value="${escapeHtml(goal?.score ?? 0)}" required></label>
      <label>Visibilidade<select name="visibility">${selectedOptions(["privada", "pública"], goal?.visibility ?? "privada")}</select></label>
      ${publicGoalChoices(selectedOwners)}
      <label>Status<select name="status">${selectedOptions(goalStatuses, goal?.status ?? goalStatuses[0])}</select></label>
      <button type="submit">${goal ? "Salvar" : "Criar meta"}</button>
      ${goal ? `<button type="button" class="quiet-button" data-action="close-edit">Cancelar edição</button>` : ""}
    </form>`;
}

function goalOwners(goalId) {
  return state.data.goalOwners
    .filter((owner) => owner.goal_id === goalId)
    .map((owner) => owner.username)
    .sort((left, right) => left.localeCompare(right, "pt-BR"));
}

function stepEditor(step, goalId) {
  return `
    <details class="step-edit">
      <summary class="step-summary" aria-label="Editar step: ${escapeHtml(step.title)}" title="Clique no step para editar"><strong>${escapeHtml(step.title)}</strong></summary>
      <form class="step-form" data-form="save-step" data-goal-id="${goalId}" data-step-id="${step.id}">
        <label>Step<input name="title" value="${escapeHtml(step.title)}" required maxlength="200"></label>
        <label>Status<select name="status">${selectedOptions(stepStatuses, step.status)}</select></label>
        <button type="submit">Salvar</button>
      </form>
    </details>`;
}

function managementGoalCard(goal) {
  const steps = state.data.steps.filter((step) => step.goal_id === goal.id).sort((a, b) => a.id - b.id);
  const nextGoalStatus = goal.status === goalStatuses[0] ? goalStatuses[1] : goalStatuses[0];
  return `
    <article class="card goal-card">
      <div class="goal-card-header">
        <details class="goal-edit">
          <summary class="goal-summary" aria-label="Editar meta: ${escapeHtml(goal.title)}" title="Clique na meta para editar">
            <div class="goal-copy"><h2>${escapeHtml(goal.title)}</h2><p>${escapeHtml(goal.description || "Sem descrição.")}</p></div>
            <div class="goal-metadata">
              <span><strong>Ano</strong>${escapeHtml(goal.year)}</span>
              <span><strong>Pontuação</strong>${escapeHtml(goal.score)}</span>
              <span><strong>Visibilidade</strong>${escapeHtml(goal.visibility)}</span>
            </div>
          </summary>
          ${goalForm(goal)}
        </details>
        <div class="goal-actions">
          <button type="button" class="status-cycle-button${goal.status === "Realizado" ? " status-complete" : ""}" data-action="goal-status" data-id="${goal.id}" aria-label="Status da meta ${escapeHtml(goal.title)}: ${escapeHtml(goal.status)}. Avançar para ${escapeHtml(nextGoalStatus)}" title="Clique para alternar o status">${escapeHtml(goal.status)}</button>
          <button type="button" class="icon-delete" data-action="delete-goal" data-id="${goal.id}" aria-label="Excluir meta: ${escapeHtml(goal.title)}" title="Excluir meta">×</button>
        </div>
      </div>
      <section class="offensive">
        <h3>Ofensiva</h3>
        <ul class="step-list">${steps.length ? steps.map((step) => {
          const next = stepStatuses[(stepStatuses.indexOf(step.status) + 1) % stepStatuses.length];
          return `<li class="step-row">
            <div class="step-content">
              ${stepEditor(step, goal.id)}
            </div>
            <div class="step-actions">
              <button type="button" class="status-cycle-button${step.status === "Feito" ? " status-complete" : ""}${step.status === "Em andamento" ? " status-in-progress" : ""}" data-action="step-status" data-id="${step.id}" aria-label="Status do step ${escapeHtml(step.title)}: ${escapeHtml(step.status)}. Avançar para ${escapeHtml(next)}" title="Clique para avançar o status">${escapeHtml(step.status)}</button>
              <button type="button" class="icon-delete" data-action="delete-step" data-id="${step.id}" aria-label="Excluir step: ${escapeHtml(step.title)}" title="Excluir step">×</button>
            </div>
          </li>`;
        }).join("") : '<li class="muted step-empty">Nenhum step adicionado.</li>'}</ul>
        <details class="add-step">
          <summary class="quiet-button">Adicionar step</summary>
          <form class="step-form" data-form="save-step" data-goal-id="${goal.id}">
            <label>Step<input name="title" placeholder="Nome do step" required maxlength="200"></label>
            <label>Status<select name="status">${selectedOptions(stepStatuses, stepStatuses[0])}</select></label>
            <button type="submit">Adicionar</button>
          </form>
        </details>
      </section>
    </article>`;
}

function renderManagement() {
  const goals = state.data.goals
    .filter((goal) => goalOwners(goal.id).includes(state.profile.username))
    .sort((a, b) => b.year - a.year || a.title.localeCompare(b.title, "pt-BR"));
  return `
    ${pageHeading("Seu planejamento", "Gerenciamento", "Organize metas e acompanhe cada passo da sua ofensiva.")}
    ${noticeMarkup()}
    <details class="create-goal">
      <summary class="button-link">Criar nova meta</summary>
      ${goalForm()}
    </details>
    <div class="goal-grid">${goals.length
      ? goals.map(managementGoalCard).join("")
      : '<div class="empty-state"><h2>Você ainda não tem metas</h2><p>Crie sua primeira meta para começar a acompanhar seu progresso.</p></div>'}
    </div>`;
}

function targetInteractions(targetType, targetId) {
  const targetLikes = state.data.likes.filter((like) => like.target_type === targetType && like.target_id === targetId);
  const targetComments = state.data.comments
    .filter((comment) => comment.target_type === targetType && comment.target_id === targetId)
    .sort((a, b) => a.id - b.id);
  const ownLike = targetLikes.find((like) => like.username === state.profile.username);
  const buttons = reactions.map((reaction) => {
    const users = targetLikes.filter((like) => like.reaction === reaction).map((like) => like.username).sort((a, b) => a.localeCompare(b, "pt-BR"));
    const userList = users.join(", ");
    const title = userList ? `${reaction}: ${userList}` : reaction;
    return `<button type="button" class="emoji-button ${ownLike?.reaction === reaction ? "selected" : ""}" data-action="react" data-target-type="${targetType}" data-target-id="${targetId}" data-reaction="${reaction}" aria-label="Curtir com ${reaction}; ${users.length} reações${userList ? `. Usuários: ${escapeHtml(userList)}` : ""}" title="${escapeHtml(title)}">${reaction} <span>${users.length}</span></button>`;
  }).join("");
  return `
    <div class="interactions">
      <div class="interaction-actions">
        <div class="reaction-form">${buttons}</div>
        <details class="comment-toggle">
          <summary class="quiet-button">Comentar</summary>
          <form class="comment-form" data-form="comment" data-target-type="${targetType}" data-target-id="${targetId}">
            <label class="sr-only" for="comment-${targetType}-${targetId}">Adicionar comentário</label>
            <input id="comment-${targetType}-${targetId}" name="text" maxlength="500" placeholder="Escreva um comentário..." required>
            <button type="submit">Enviar</button>
          </form>
        </details>
      </div>
      <ul class="comments">${targetComments.map((comment) => `<li><strong>${escapeHtml(comment.username)}</strong><span>${escapeHtml(comment.text)}</span><time>${escapeHtml(comment.created_at)}</time></li>`).join("")}</ul>
    </div>`;
}

function statusIcon(status) {
  const icons = {
    "Realizado": ["✓", "complete"],
    "Feito": ["✓", "complete"],
    "Em andamento": ["◐", "progress"],
    "Não realizado": ["○", "pending"],
    "Não iniciado": ["○", "pending"],
  };
  const [icon, stateName] = icons[status] ?? ["•", "pending"];
  return `<span class="status-icon status-${stateName}" role="img" aria-label="${escapeHtml(status)}" title="${escapeHtml(status)}">${icon}</span>`;
}

function visualizationGoalCard(goal) {
  const steps = state.data.steps.filter((step) => step.goal_id === goal.id).sort((a, b) => a.id - b.id);
  const owners = goalOwners(goal.id);
  return `
    <article class="card shared-goal">
      <div class="shared-goal-layout">
        <div class="shared-goal-content">
          <div class="shared-goal-heading">
            <div><h4>${escapeHtml(goal.title)}</h4><p>${escapeHtml(goal.description)}</p></div>
            ${statusIcon(goal.status)}
          </div>
          <p class="score-line">${escapeHtml(goal.score)} pontos</p>
          <p class="shared-owners"><strong>Responsáveis:</strong> ${escapeHtml(owners.join(", "))}</p>
          <section class="offensive">
            <details class="shared-offensive">
              <summary><h5>Ofensiva</h5></summary>
              <ul class="shared-steps">${steps.length ? steps.map((step) => `
                <li class="shared-step">
                  <div class="shared-step-layout">
                    <div class="shared-step-content"><div class="shared-step-heading"><strong>${escapeHtml(step.title)}</strong>${statusIcon(step.status)}</div></div>
                    <aside class="shared-step-actions" aria-label="Interações com o step">${targetInteractions("step", step.id)}</aside>
                  </div>
                </li>`).join("") : '<li class="muted">Nenhum step.</li>'}
              </ul>
            </details>
          </section>
        </div>
        <aside class="shared-goal-actions" aria-label="Interações com a meta">${targetInteractions("goal", goal.id)}</aside>
      </div>
    </article>`;
}

function renderVisualization() {
  const visibleGoals = state.data.goals.filter((goal) => (
    goal.visibility === "pública" || goalOwners(goal.id).includes(state.profile.username)
  ));
  const years = [...new Set(visibleGoals.map((goal) => goal.year))].sort((a, b) => b - a);
  const yearMarkup = years.map((year) => {
    const goalsInYear = visibleGoals.filter((goal) => goal.year === year);
    const owners = [...new Set(goalsInYear.map((goal) => goal.owner))].sort((a, b) => a.localeCompare(b, "pt-BR"));
    return `<section class="year-group"><h2>${escapeHtml(year)}</h2>${owners.map((owner) => {
      const avatar = state.data.users.find((user) => user.username === owner)?.avatar ?? avatars[0];
      return `<section class="owner-group"><h3 class="owner-heading"><img src="/avatars/${escapeHtml(avatar)}" alt=""><span>${escapeHtml(owner)}</span></h3>${goalsInYear.filter((goal) => goal.owner === owner).map(visualizationGoalCard).join("")}</section>`;
    }).join("")}</section>`;
  }).join("");
  return `
    ${pageHeading("Metas compartilhadas", "Visualização", "Acompanhe suas metas e as metas públicas da comunidade.")}
    ${noticeMarkup()}
    ${yearMarkup || '<div class="empty-state"><h2>Nenhuma meta para exibir</h2><p>As suas metas e as metas públicas aparecerão aqui.</p></div>'}`;
}

function renderResults() {
  const visibleGoals = state.data.goals.filter((goal) => (
    goal.visibility === "pública" || goalOwners(goal.id).includes(state.profile.username)
  ));
  const achieved = visibleGoals
    .filter((goal) => goal.status === "Realizado")
    .sort((a, b) => b.year - a.year || a.title.localeCompare(b.title, "pt-BR"));
  const currentYear = new Date().getFullYear();
  const years = [...new Set([currentYear, ...achieved.map((goal) => goal.year)])].sort((a, b) => b - a);
  const rankings = years.map((year) => {
    const totals = new Map();
    for (const goal of achieved.filter((item) => item.year === year)) {
      const owners = goalOwners(goal.id);
      for (const username of owners.length ? owners : [goal.owner]) {
        const total = totals.get(username) ?? { goals: 0, points: 0 };
        total.goals += 1;
        total.points += Number(goal.score) || 0;
        totals.set(username, total);
      }
    }
    const rows = [...totals.entries()].sort((a, b) => (
      b[1].goals - a[1].goals || b[1].points - a[1].points || a[0].localeCompare(b[0], "pt-BR")
    ));
    return `<article class="card ranking ${year === currentYear ? "current-year" : ""}"><h3>${year}${year === currentYear ? " · Ano atual" : ""}</h3><ol>${rows.length
      ? rows.map(([username, totalsForUser], index) => `<li><span class="rank-number">${String(index + 1).padStart(2, "0")}</span><strong>${escapeHtml(username)}</strong><span>${totalsForUser.goals} metas</span><span>${totalsForUser.points} pontos</span></li>`).join("")
      : '<li class="muted">Sem metas realizadas neste ano.</li>'}</ol></article>`;
  }).join("");
  return `
    ${pageHeading("Conquistas", "Resultados", "Metas realizadas e pontuação por ano.")}
    ${noticeMarkup()}
    <section class="card results-list"><h2>Metas conquistadas</h2><ul>${achieved.length
      ? achieved.map((goal) => `<li><span class="achieved-title">${escapeHtml(goal.title)}</span><span>${escapeHtml(goalOwners(goal.id).join(", "))}</span><span>${escapeHtml(goal.year)}</span><strong>${escapeHtml(goal.score)} pts</strong></li>`).join("")
      : '<li class="muted">Nenhuma meta realizada ainda.</li>'}</ul></section>
    <section><h2>Ranking por ano</h2><div class="ranking-grid">${rankings}</div></section>`;
}

function renderGoodGoals() {
  return `
    ${pageHeading("Orientação", "Boas metas", "Transforme intenções em objetivos claros e realizáveis.")}
    <article class="card prose">
      <p>Uma boa meta é <strong>quantitativa</strong>: ela define o que será medido e qual resultado você pretende alcançar. Assim, ao final do período, é possível saber claramente se a meta foi concluída.</p>
      <p>Defina também um <strong>prazo</strong>. Neste site, cada meta é associada a um ano, que determina quando você pretende concluí-la.</p>
      <h2>Exemplos ruins</h2>
      <ul><li>“Melhorar minha saúde.”</li><li>“Ler mais livros.”</li><li>“Economizar dinheiro.”</li><li>“Aprender um idioma.”</li></ul>
      <h2>Exemplos bons</h2>
      <ul><li>“Ler 12 livros até o fim de 2027.”</li><li>“Economizar R$ 6.000 até dezembro de 2027.”</li><li>“Fazer exercícios 3 vezes por semana durante 40 semanas de 2027.”</li><li>“Concluir um curso de idioma com 80 horas de estudo até o fim de 2027.”</li></ul>
    </article>`;
}

async function loadProfile() {
  const { data, error } = await state.client.rpc("my_profile");
  if (error) throw error;
  state.profile = Array.isArray(data) ? data[0] ?? null : data ?? null;
}

async function loadData() {
  const tables = ["users", "goals", "goal_owners", "steps", "likes", "comments"];
  const results = await Promise.all(tables.map((table) => state.client.from(table).select("*")));
  const failed = results.find((result) => result.error);
  if (failed?.error) throw failed.error;
  state.data = Object.fromEntries(tables.map((table, index) => [table === "goal_owners" ? "goalOwners" : table, results[index].data ?? []]));
}

async function loadNotifications() {
  if (!state.profile) return;
  const [notificationsResult, unreadCountResult] = await Promise.all([
    state.client.from("notifications")
      .select("id, message, created_at, read_at")
      .eq("recipient_username", state.profile.username)
      .order("created_at", { ascending: false })
      .limit(30),
    state.client.from("notifications")
      .select("id", { count: "exact", head: true })
      .eq("recipient_username", state.profile.username)
      .is("read_at", null),
  ]);
  const error = notificationsResult.error || unreadCountResult.error;
  if (error) {
    state.notificationError = error.message || "Falha ao carregar notificações.";
    renderNotificationArea();
    throw error;
  }
  state.notifications = notificationsResult.data ?? [];
  state.unreadNotificationCount = unreadCountResult.count ?? 0;
  state.notificationError = "";
  renderNotificationArea();
}

function startNotificationPolling() {
  if (notificationPollingTimer !== null) return;
  notificationPollingTimer = window.setInterval(() => {
    if (!state.profile || document.visibilityState === "hidden") return;
    void loadNotifications().catch((error) => {
      state.notificationError = error.message || "Falha ao atualizar notificações.";
      renderNotificationArea();
    });
  }, 30_000);
}

function stopNotificationPolling() {
  if (notificationPollingTimer === null) return;
  window.clearInterval(notificationPollingTimer);
  notificationPollingTimer = null;
}

async function renderRoute() {
  state.notificationsOpen = false;
  updateHeader();
  if (state.recoveryMode) {
    app.innerHTML = passwordRecoveryPage();
    return;
  }
  const route = currentRoute();
  if (!state.session) {
    app.innerHTML = route === "/boas-metas" ? renderGoodGoals() : loginPage();
    return;
  }

  try {
    await loadProfile();
  } catch (error) {
    renderError(error.message);
    return;
  }
  updateHeader();
  if (state.profile) {
    try {
      await loadNotifications();
    } catch (error) {
      state.notificationError = error.message || "Falha ao carregar notificações.";
      renderNotificationArea();
    }
    startNotificationPolling();
  } else {
    stopNotificationPolling();
    state.notifications = [];
    state.unreadNotificationCount = 0;
    state.notificationError = "";
  }
  if (route === "/boas-metas") {
    app.innerHTML = renderGoodGoals();
    return;
  }
  if (!state.profile) {
    app.innerHTML = profilePage();
    return;
  }
  if (route === "/") {
    go("/gerenciamento");
    return;
  }
  if (route === "/perfil") {
    app.innerHTML = `${profilePage()}<div class="account-security"><button type="button" class="quiet-button" data-action="reset-password">Enviar link para redefinir senha</button></div>`;
    return;
  }
  const renderers = {
    "/gerenciamento": renderManagement,
    "/visualizacao": renderVisualization,
    "/resultados": renderResults,
  };
  const renderer = renderers[route];
  if (!renderer) {
    app.innerHTML = `<section class="empty-state"><h1>Página não encontrada</h1><a class="button-link" href="#/gerenciamento">Voltar</a></section>`;
    return;
  }
  try {
    await loadData();
    app.innerHTML = renderer();
  } catch (error) {
    renderError(error.message);
  }
}

async function refresh(message = "") {
  setNotice(message);
  await renderRoute();
}

function formValues(form) {
  const values = Object.fromEntries(new FormData(form).entries());
  values.coowners = new FormData(form).getAll("coowners");
  return values;
}

async function submitForm(form) {
  const values = formValues(form);
  const formType = form.dataset.form;
  if (formType === "login") {
    const { error } = await state.client.auth.signInWithPassword({ email: values.email, password: values.password });
    if (error) throw error;
    state.session = (await state.client.auth.getSession()).data.session;
    setNotice("");
    await renderRoute();
    return;
  }
  if (formType === "signup") {
    const { data, error } = await state.client.auth.signUp({
      email: values.email,
      password: values.password,
      options: { emailRedirectTo: window.location.origin },
    });
    if (error) throw error;
    if (data.session) {
      state.session = data.session;
      await renderRoute();
    } else {
      setNotice("Conta criada. Confirme seu email e depois entre para concluir o perfil.");
      await renderRoute();
    }
    return;
  }
  if (formType === "update-password") {
    if (values.password.length < 8 || values.password !== values["password-confirm"]) {
      throw new Error("As senhas devem coincidir e ter pelo menos 8 caracteres.");
    }
    const { error } = await state.client.auth.updateUser({ password: values.password });
    if (error) throw error;
    state.recoveryMode = false;
    setNotice("Senha atualizada.");
    await renderRoute();
    return;
  }
  if (formType === "create-profile" || formType === "update-profile") {
    const avatar = values.avatar;
    const age = Number(values.age);
    const { error } = formType === "create-profile"
      ? await state.client.rpc("create_profile", {
        p_username: values.username.trim(),
        p_age: age,
        p_avatar: avatar,
      })
      : await state.client.rpc("update_my_profile", {
        p_age: age,
        p_avatar: avatar,
      });
    if (error) throw error;
    await refresh("Perfil salvo.");
    go("/boas-metas");
    return;
  }
  if (formType === "create-goal" || formType === "update-goal") {
    const goalValues = {
      p_title: values.title.trim(),
      p_description: values.description.trim(),
      p_year: Number(values.year),
      p_status: values.status,
      p_visibility: values.visibility,
      p_score: Number(values.score),
      p_coowners: values.coowners,
    };
    if (values.visibility === "privada" && values.coowners.length) {
      throw new Error("Somente metas públicas podem ser compartilhadas.");
    }
    const { error } = formType === "create-goal"
      ? await state.client.rpc("web_create_goal", goalValues)
      : await state.client.rpc("web_update_goal", { p_goal_id: Number(form.dataset.id), ...goalValues });
    if (error) throw error;
    await refresh(formType === "create-goal" ? "Meta criada." : "Meta atualizada.");
    return;
  }
  if (formType === "save-step") {
    const { error } = await state.client.rpc("web_save_step", {
      p_goal_id: Number(form.dataset.goalId),
      p_step_id: form.dataset.stepId ? Number(form.dataset.stepId) : null,
      p_title: values.title.trim(),
      p_status: values.status,
    });
    if (error) throw error;
    await refresh(form.dataset.stepId ? "Step atualizado." : "Step adicionado.");
    return;
  }
  if (formType === "comment") {
    const { error } = await state.client.from("comments").insert({
      username: state.profile.username,
      target_type: form.dataset.targetType,
      target_id: Number(form.dataset.targetId),
      text: values.text.trim(),
    });
    if (error) throw error;
    await refresh("Comentário publicado.");
  }
}

async function runAction(button) {
  const action = button.dataset.action;
  if (action === "toggle-notifications") {
    state.notificationsOpen = !state.notificationsOpen;
    if (state.notificationsOpen) {
      await loadNotifications();
      if (state.unreadNotificationCount) {
        const { error } = await state.client.rpc("web_mark_notifications_read", {
          p_notification_ids: null,
        });
        if (error) throw error;
        const readAt = new Date().toISOString();
        state.notifications = state.notifications.map((notification) => (
          notification.read_at ? notification : { ...notification, read_at: readAt }
        ));
        state.unreadNotificationCount = 0;
      }
    }
    renderNotificationArea();
    return;
  }
  if (action === "logout") {
    const { error } = await state.client.auth.signOut();
    if (error) throw error;
    stopNotificationPolling();
    state.session = null;
    state.profile = null;
    state.data = null;
    state.notifications = [];
    state.unreadNotificationCount = 0;
    state.notificationsOpen = false;
    state.notificationError = "";
    go("/");
    await renderRoute();
    return;
  }
  if (action === "reload") {
    await renderRoute();
    return;
  }
  if (action === "profile-cancel") {
    go("/boas-metas");
    return;
  }
  if (action === "close-edit") {
    button.closest("details")?.removeAttribute("open");
    return;
  }
  if (action === "reset-password") {
    const email = document.querySelector('input[name="email"]')?.value.trim() || state.session?.user.email;
    if (!email) throw new Error("Informe seu email no campo acima antes de solicitar a redefinição.");
    const { error } = await state.client.auth.resetPasswordForEmail(email, {
      redirectTo: window.location.origin,
    });
    if (error) throw error;
    setNotice("Enviamos um link de redefinição para seu email.");
    await renderRoute();
    return;
  }
  if (action === "goal-status") {
    const { error } = await state.client.rpc("web_toggle_goal_status", { p_goal_id: Number(button.dataset.id) });
    if (error) throw error;
    await refresh("Status da meta atualizado.");
    return;
  }
  if (action === "step-status") {
    const step = state.data.steps.find((item) => item.id === Number(button.dataset.id));
    if (!step) throw new Error("Step não encontrado.");
    const nextStatus = stepStatuses[(stepStatuses.indexOf(step.status) + 1) % stepStatuses.length];
    const { error } = await state.client.rpc("web_save_step", {
      p_goal_id: step.goal_id,
      p_step_id: step.id,
      p_title: step.title,
      p_status: nextStatus,
    });
    if (error) throw error;
    await refresh("Status do step atualizado.");
    return;
  }
  if (action === "delete-goal") {
    if (!window.confirm("Excluir esta meta e seus steps?")) return;
    const { error } = await state.client.rpc("web_delete_goal", { p_goal_id: Number(button.dataset.id) });
    if (error) throw error;
    await refresh("Meta excluída.");
    return;
  }
  if (action === "delete-step") {
    if (!window.confirm("Excluir este step?")) return;
    const { error } = await state.client.rpc("web_delete_step", { p_step_id: Number(button.dataset.id) });
    if (error) throw error;
    await refresh("Step excluído.");
    return;
  }
  if (action === "react") {
    const targetType = button.dataset.targetType;
    const targetId = Number(button.dataset.targetId);
    const reaction = button.dataset.reaction;
    const ownReaction = state.data.likes.find((like) => (
      like.username === state.profile.username
      && like.target_type === targetType
      && like.target_id === targetId
    ));
    if (ownReaction?.reaction === reaction) {
      const { error } = await state.client.from("likes")
        .delete()
        .eq("username", state.profile.username)
        .eq("target_type", targetType)
        .eq("target_id", targetId);
      if (error) throw error;
    } else {
      const { error } = await state.client.from("likes").upsert({
        username: state.profile.username,
        target_type: targetType,
        target_id: targetId,
        reaction,
      }, { onConflict: "username,target_type,target_id" });
      if (error) throw error;
    }
    await refresh();
  }
}

async function handleSubmit(event) {
  const form = event.target.closest("form[data-form]");
  if (!form) return;
  event.preventDefault();
  if (state.busy) return;
  state.busy = true;
  const submitButton = form.querySelector('button[type="submit"]');
  if (submitButton) submitButton.disabled = true;
  try {
    await submitForm(form);
  } catch (error) {
    setNotice(error.message || "A operação não foi concluída.", true);
    await renderRoute();
  } finally {
    state.busy = false;
    if (submitButton?.isConnected) submitButton.disabled = false;
  }
}

async function handleClick(event) {
  const button = event.target.closest("[data-action]");
  if (!button || state.busy) return;
  state.busy = true;
  button.disabled = true;
  try {
    await runAction(button);
  } catch (error) {
    setNotice(error.message || "A operação não foi concluída.", true);
    await renderRoute();
  } finally {
    state.busy = false;
    if (button.isConnected) button.disabled = false;
  }
}

function updateVisibilityFields(event) {
  const select = event.target.closest('select[name="visibility"]');
  if (!select) return;
  const fieldset = select.form.querySelector(".coowner-fieldset");
  const privateGoal = select.value === "privada";
  fieldset?.querySelectorAll('input[name="coowners"]').forEach((input) => {
    input.disabled = privateGoal;
    if (privateGoal) input.checked = false;
  });
  if (fieldset) fieldset.classList.toggle("disabled-fieldset", privateGoal);
}

function showConfigurationError() {
  navigation.hidden = true;
  notificationArea.hidden = true;
  profileLink.hidden = true;
  siteHeader.classList.remove("has-notifications");
  app.innerHTML = `
    <section class="empty-state">
      <h1>Configure o acesso ao Supabase</h1>
      <p>Copie <code>public/supabase-config.example.js</code> para <code>public/supabase-config.js</code> e informe a URL do projeto e a chave pública (publishable/anon).</p>
      <p class="form-error">Não coloque aqui a senha do banco nem a chave <code>service_role</code>.</p>
    </section>`;
}

async function boot() {
  if (
    !SUPABASE_URL.startsWith("https://")
    || !SUPABASE_PUBLISHABLE_KEY
    || SUPABASE_PUBLISHABLE_KEY.startsWith("SUBSTITUA_")
  ) {
    showConfigurationError();
    return;
  }
  state.client = createClient(SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, {
    auth: { autoRefreshToken: true, persistSession: true, detectSessionInUrl: true },
  });
  state.client.auth.onAuthStateChange((event, session) => {
    if (state.session?.user.id !== session?.user.id) {
      stopNotificationPolling();
      state.notifications = [];
      state.unreadNotificationCount = 0;
      state.notificationsOpen = false;
      state.notificationError = "";
    }
    state.session = session;
    if (event === "PASSWORD_RECOVERY") state.recoveryMode = true;
    state.profile = null;
    state.data = null;
    window.setTimeout(() => void renderRoute(), 0);
  });
  const { data, error } = await state.client.auth.getSession();
  if (error) {
    renderError(error.message);
    return;
  }
  state.session = data.session;
  await renderRoute();
}

document.addEventListener("submit", (event) => void handleSubmit(event));
document.addEventListener("click", (event) => void handleClick(event));
document.addEventListener("click", (event) => {
  if (!state.notificationsOpen || event.target.closest("#notification-area")) return;
  state.notificationsOpen = false;
  renderNotificationArea();
});
document.addEventListener("change", updateVisibilityFields);
window.addEventListener("hashchange", () => void renderRoute());
void boot();
