const searchForm = document.querySelector("#search-form");
const radar = document.querySelector("#radar");
const searchStatus = document.querySelector("#search-status");
const jobResults = document.querySelector("#job-results");
let activeSearchId = null;
let currentPage = 1;
let renderedCount = -1;

if (jobResults) {
  jobResults.addEventListener("click", async (event) => {
    const link = event.target.closest("[data-results-page]");
    if (!link || !activeSearchId) return;

    event.preventDefault();
    currentPage = Number(link.dataset.resultsPage);
    try {
      const response = await fetch(`/pesquisa/${activeSearchId}/status/?page=${currentPage}`);
      if (!response.ok) throw new Error("Não foi possível carregar esta página.");
      const status = await response.json();
      jobResults.innerHTML = status.html;
      renderedCount = status.jobs_found;
    } catch (error) {
      if (searchStatus) searchStatus.textContent = error.message;
    }
  });
}

if (searchForm) {
  searchForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = document.querySelector("#search-button");
    radar?.classList.add("active");
    if (searchStatus) searchStatus.textContent = "Iniciando pesquisa";
    if (jobResults) {
      jobResults.innerHTML = `
        <div class="col-span-full rounded-2xl border border-dashed border-slate-800 p-10 text-center text-slate-400">
          Aguardando as primeiras vagas...
        </div>`;
    }
    if (button) {
      button.disabled = true;
      button.textContent = "Pesquisando...";
    }

    try {
      const response = await fetch(searchForm.action, {
        method: "POST",
        body: new FormData(searchForm),
        headers: { "X-Requested-With": "XMLHttpRequest" },
      });
      if (!response.ok) throw new Error("Não foi possível iniciar a pesquisa.");
      const { history_id: historyId } = await response.json();
      activeSearchId = historyId;
      currentPage = 1;
      renderedCount = -1;
      const poll = async () => {
        try {
          const statusResponse = await fetch(
            `/pesquisa/${historyId}/status/?page=${currentPage}`,
          );
          if (!statusResponse.ok) throw new Error("Falha ao consultar o status.");
          const status = await statusResponse.json();
          const matchesFound = status.matches_found ?? status.jobs_found;

          if ((matchesFound !== renderedCount || status.status !== "running") && jobResults) {
            renderedCount = matchesFound;
            jobResults.innerHTML = status.html;
          }

          if (status.status === "running") {
            if (searchStatus) {
              searchStatus.textContent = status.jobs_found
                ? `${status.jobs_found} vaga(s) coletadas; ${status.ai_processed} comparada(s) com o currículo; ${matchesFound} compatível(is); processando embeddings`
                : "Buscando vagas no InfoJobs";
            }
            window.setTimeout(poll, 1200);
            return;
          }

          radar?.classList.remove("active");
          if (status.status === "cancelled") {
            if (searchStatus) searchStatus.textContent = "Pesquisa cancelada";
          } else if (status.error_message) {
            if (searchStatus) {
              searchStatus.textContent = `Pesquisa concluída com avisos: ${status.error_message}`;
            }
          } else if (searchStatus) {
            searchStatus.textContent = `Pesquisa concluída: ${matchesFound} compatível(is) em ${status.jobs_found} vaga(s)`;
          }
          if (button) {
            button.disabled = false;
            button.textContent = "Buscar vagas";
          }
        } catch {
          window.setTimeout(poll, 3000);
        }
      };
      await poll();
    } catch (error) {
      radar?.classList.remove("active");
      if (searchStatus) searchStatus.textContent = error.message;
      if (button) {
        button.disabled = false;
        button.textContent = "Buscar vagas";
      }
    }
  });
}
