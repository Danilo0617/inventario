(function () {
  const STATE_STORE = (window.__daymDataTableState =
    window.__daymDataTableState || new Map());

  function normalizeText(value) {
    return String(value || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .trim();
  }

  function getOrCreateState(tableId, defaultRowsPerPage) {
    if (!STATE_STORE.has(tableId)) {
      STATE_STORE.set(tableId, {
        filtersVisible: false,
        columnFilters: {},
        search: "",
        hiddenColumns: new Set(),
        rowsPerPage: defaultRowsPerPage || 10,
        page: 1,
      });
    }
    return STATE_STORE.get(tableId);
  }

  function closeAllColumnMenus(exceptMenu) {
    document.querySelectorAll("[data-dt-columns-menu]").forEach((menu) => {
      if (menu !== exceptMenu) {
        menu.classList.add("hidden");
        const wrapper = menu.closest("[data-dt-columns-wrapper]");
        const btn = wrapper?.querySelector("[data-dt-columns-btn]");
        if (btn) btn.setAttribute("aria-expanded", "false");
      }
    });
  }

  function initDataTable(container) {
    if (!container || container.dataset.dtInitialized === "true") return;

    const table = container.querySelector("table");
    const thead = table?.querySelector("thead");
    const tbody = table?.querySelector("tbody");
    const headerRow = thead?.querySelector("tr");
    if (!table || !thead || !tbody || !headerRow) return;

    container.dataset.dtInitialized = "true";

    const tableId =
      container.dataset.datatableId ||
      "dt-" + Math.random().toString(36).slice(2, 9);
    const defaultSizeRaw = container.dataset.defaultPageSize || "10";
    const defaultSize =
      defaultSizeRaw === "all" ? "all" : parseInt(defaultSizeRaw, 10) || 10;
    const state = getOrCreateState(tableId, defaultSize);

    const headerCells = Array.from(headerRow.children);
    const columns = headerCells.map((th, index) => ({
      index,
      label: (th.textContent || "").trim() || `Columna ${index + 1}`,
      noFilter: th.dataset.noFilter === "true",
    }));

    // Limpiar índices de columnas que ya no existan tras un swap
    state.hiddenColumns.forEach((colIdx) => {
      if (colIdx >= columns.length) state.hiddenColumns.delete(colIdx);
    });

    // Construir fila de filtros por columna en <thead>
    let filterRow = thead.querySelector("tr.dt-filter-row");
    if (filterRow) filterRow.remove();

    filterRow = document.createElement("tr");
    filterRow.className = "dt-filter-row hidden bg-gray-50/70 border-t border-gray-200";
    const filterCells = [];
    const filterInputs = [];

    columns.forEach((col) => {
      const th = document.createElement("th");
      th.className = "px-3 py-2 font-normal";
      if (!col.noFilter) {
        const input = document.createElement("input");
        input.type = "text";
        input.value = state.columnFilters[col.index] || "";
        input.placeholder = `Filtrar ${col.label}...`;
        input.setAttribute("aria-label", `Filtrar ${col.label}`);
        input.dataset.dtColFilter = String(col.index);
        input.className =
          "w-full min-w-[90px] px-2 py-1 text-xs text-gray-700 bg-white border border-gray-200 rounded-md focus:outline-none focus:ring-1 focus:ring-blue-500/30 focus:border-blue-400 placeholder-gray-400";
        input.addEventListener("input", () => {
          state.columnFilters[col.index] = input.value;
          state.page = 1;
          apply();
        });
        th.appendChild(input);
        filterInputs.push({ colIndex: col.index, input });
      }
      filterRow.appendChild(th);
      filterCells.push(th);
    });
    thead.appendChild(filterRow);

    // Referencias de controles
    const toggleFilterBtn = container.querySelector("[data-dt-toggle-filter]");
    const filterLabel = container.querySelector("[data-dt-filter-label]");
    const filterBadge = container.querySelector("[data-dt-filter-badge]");

    const columnsBtn = container.querySelector("[data-dt-columns-btn]");
    const columnsMenu = container.querySelector("[data-dt-columns-menu]");
    const columnsList = container.querySelector("[data-dt-columns-list]");
    const columnsBadge = container.querySelector("[data-dt-columns-badge]");
    const showAllColsBtn = container.querySelector("[data-dt-columns-show-all]");

    const searchInput = container.querySelector("[data-dt-search]");
    const searchClearBtn = container.querySelector("[data-dt-search-clear]");

    const pageSizeSelect = container.querySelector("[data-dt-page-size]");
    const rangeEl = container.querySelector("[data-dt-range]");
    const pageInfoEl = container.querySelector("[data-dt-page-info]");
    const firstBtn = container.querySelector("[data-dt-first]");
    const prevBtn = container.querySelector("[data-dt-prev]");
    const nextBtn = container.querySelector("[data-dt-next]");
    const lastBtn = container.querySelector("[data-dt-last]");

    // Poblar lista de columnas en el menú Hide columns
    const columnCheckboxes = [];
    if (columnsList) {
      columnsList.innerHTML = "";
      columns.forEach((col) => {
        const label = document.createElement("label");
        label.className =
          "flex items-center gap-2 px-2 py-1.5 rounded-md hover:bg-gray-50 cursor-pointer text-xs text-gray-700 select-none";

        const checkbox = document.createElement("input");
        checkbox.type = "checkbox";
        checkbox.checked = !state.hiddenColumns.has(col.index);
        checkbox.className =
          "rounded border-gray-300 text-blue-600 focus:ring-blue-500";
        checkbox.addEventListener("change", () => {
          const visibleCount = columns.length - state.hiddenColumns.size;
          if (!checkbox.checked && visibleCount <= 1) {
            // Mantener al menos 1 columna visible
            checkbox.checked = true;
            return;
          }
          if (checkbox.checked) {
            state.hiddenColumns.delete(col.index);
          } else {
            state.hiddenColumns.add(col.index);
          }
          apply();
        });

        const text = document.createElement("span");
        text.className = "truncate";
        text.textContent = col.label;

        label.appendChild(checkbox);
        label.appendChild(text);
        columnsList.appendChild(label);
        columnCheckboxes.push({ colIndex: col.index, checkbox });
      });
    }

    // Eventos de Show / Hide filters
    if (toggleFilterBtn) {
      toggleFilterBtn.addEventListener("click", () => {
        state.filtersVisible = !state.filtersVisible;
        apply();
        if (state.filtersVisible) {
          const firstVisible = filterInputs.find(
            ({ colIndex }) => !state.hiddenColumns.has(colIndex)
          );
          if (firstVisible) {
            firstVisible.input.focus();
          }
        }
      });
    }

    // Eventos de Hide columns dropdown
    if (columnsBtn && columnsMenu) {
      columnsBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        const isHidden = columnsMenu.classList.contains("hidden");
        closeAllColumnMenus(columnsMenu);
        if (isHidden) {
          columnsMenu.classList.remove("hidden");
          columnsBtn.setAttribute("aria-expanded", "true");
        } else {
          columnsMenu.classList.add("hidden");
          columnsBtn.setAttribute("aria-expanded", "false");
        }
        apply();
      });

      columnsMenu.addEventListener("click", (event) => {
        event.stopPropagation();
      });
    }

    if (showAllColsBtn) {
      showAllColsBtn.addEventListener("click", () => {
        state.hiddenColumns.clear();
        columnCheckboxes.forEach(({ checkbox }) => {
          checkbox.checked = true;
        });
        apply();
      });
    }

    // Eventos de Search
    if (searchInput) {
      searchInput.value = state.search;
      searchInput.addEventListener("input", () => {
        state.search = searchInput.value;
        state.page = 1;
        apply();
      });
    }

    if (searchClearBtn && searchInput) {
      searchClearBtn.addEventListener("click", () => {
        searchInput.value = "";
        state.search = "";
        state.page = 1;
        apply();
        searchInput.focus();
      });
    }

    // Eventos de Rows per page y paginación
    if (pageSizeSelect) {
      pageSizeSelect.value = String(state.rowsPerPage);
      pageSizeSelect.addEventListener("change", () => {
        state.rowsPerPage =
          pageSizeSelect.value === "all"
            ? "all"
            : parseInt(pageSizeSelect.value, 10) || 10;
        state.page = 1;
        apply();
      });
    }

    let currentTotalPages = 1;

    if (firstBtn) {
      firstBtn.addEventListener("click", () => {
        state.page = 1;
        apply();
      });
    }
    if (prevBtn) {
      prevBtn.addEventListener("click", () => {
        if (state.page > 1) {
          state.page -= 1;
          apply();
        }
      });
    }
    if (nextBtn) {
      nextBtn.addEventListener("click", () => {
        if (state.page < currentTotalPages) {
          state.page += 1;
          apply();
        }
      });
    }
    if (lastBtn) {
      lastBtn.addEventListener("click", () => {
        state.page = currentTotalPages;
        apply();
      });
    }

    function getDataRows() {
      return Array.from(tbody.children).filter(
        (tr) =>
          tr.tagName === "TR" &&
          tr.dataset.emptyRow !== "true" &&
          tr.dataset.dtNoResults !== "true"
      );
    }

    function apply() {
      const dataRows = getDataRows();
      const emptyRow = tbody.querySelector('tr[data-empty-row="true"]');
      let noResultsRow = tbody.querySelector('tr[data-dt-no-results="true"]');

      // 1. Visibilidad de columnas
      const visibleColCount = Math.max(1, columns.length - state.hiddenColumns.size);
      columns.forEach((col) => {
        const isHidden = state.hiddenColumns.has(col.index);
        headerCells[col.index]?.classList.toggle("hidden", isHidden);
        filterCells[col.index]?.classList.toggle("hidden", isHidden);
      });

      dataRows.forEach((row) => {
        const cells = Array.from(row.children);
        columns.forEach((col) => {
          const isHidden = state.hiddenColumns.has(col.index);
          cells[col.index]?.classList.toggle("hidden", isHidden);
        });
      });

      // Badge y estilo discreto de columnas ocultas
      const isMenuOpen = columnsMenu && !columnsMenu.classList.contains("hidden");
      if (columnsBtn) {
        if (state.hiddenColumns.size > 0 || isMenuOpen) {
          columnsBtn.className =
            "inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-lg border border-blue-300 bg-blue-50 text-blue-700 hover:bg-blue-100 transition-colors";
        } else {
          columnsBtn.className =
            "inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-lg border border-gray-200 bg-white/80 text-gray-500 hover:text-gray-800 hover:bg-gray-100 hover:border-gray-300 transition-colors";
        }
      }
      if (columnsBadge) {
        if (state.hiddenColumns.size > 0) {
          columnsBadge.textContent = String(state.hiddenColumns.size);
          columnsBadge.classList.remove("hidden");
        } else {
          columnsBadge.classList.add("hidden");
        }
      }

      // 2. Visibilidad de fila de filtros y contador activo
      filterRow.classList.toggle("hidden", !state.filtersVisible);
      const activeColFilters = Object.entries(state.columnFilters).filter(
        ([idx, val]) =>
          Number(idx) < columns.length && String(val || "").trim().length > 0
      );

      if (filterLabel) {
        filterLabel.textContent = state.filtersVisible
          ? "Hide filters"
          : "Show filters";
      }
      if (toggleFilterBtn) {
        if (state.filtersVisible || activeColFilters.length > 0) {
          toggleFilterBtn.className =
            "inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-lg border border-blue-300 bg-blue-50 text-blue-700 hover:bg-blue-100 transition-colors";
        } else {
          toggleFilterBtn.className =
            "inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-lg border border-gray-200 bg-white/80 text-gray-500 hover:text-gray-800 hover:bg-gray-100 hover:border-gray-300 transition-colors";
        }
      }
      if (filterBadge) {
        if (activeColFilters.length > 0) {
          filterBadge.textContent = String(activeColFilters.length);
          filterBadge.classList.remove("hidden");
        } else {
          filterBadge.classList.add("hidden");
        }
      }

      // Botón limpiar búsqueda
      if (searchClearBtn) {
        searchClearBtn.classList.toggle("hidden", !state.search);
      }

      // 3. Filtrado (Search global + filtros por columna)
      const normalizedSearch = normalizeText(state.search);
      const filteredRows = dataRows.filter((row) => {
        const cells = Array.from(row.children);

        if (normalizedSearch) {
          const visibleText = cells
            .filter((_, idx) => !state.hiddenColumns.has(idx))
            .map((td) => td.textContent || "")
            .join(" ");
          if (!normalizeText(visibleText).includes(normalizedSearch)) {
            return false;
          }
        }

        for (const [colIdxStr, filterVal] of activeColFilters) {
          const colIdx = Number(colIdxStr);
          const cellText = cells[colIdx]?.textContent || "";
          if (!normalizeText(cellText).includes(normalizeText(filterVal))) {
            return false;
          }
        }

        return true;
      });

      // 4. Paginación (Rows per page)
      const totalFiltered = filteredRows.length;
      const pageSize =
        state.rowsPerPage === "all"
          ? Math.max(1, totalFiltered)
          : state.rowsPerPage;
      currentTotalPages = Math.max(1, Math.ceil(totalFiltered / pageSize));
      if (state.page > currentTotalPages) state.page = currentTotalPages;
      if (state.page < 1) state.page = 1;

      const startIdx = (state.page - 1) * pageSize;
      const endIdx =
        state.rowsPerPage === "all"
          ? totalFiltered
          : Math.min(totalFiltered, startIdx + pageSize);

      dataRows.forEach((row) => row.classList.add("hidden"));
      for (let i = startIdx; i < endIdx; i++) {
        filteredRows[i].classList.remove("hidden");
      }

      // 5. Estado vacío / sin coincidencias
      if (dataRows.length === 0) {
        if (emptyRow) {
          emptyRow.classList.remove("hidden");
          const emptyTd = emptyRow.querySelector("td");
          if (emptyTd) emptyTd.colSpan = visibleColCount;
        }
        if (noResultsRow) noResultsRow.remove();
      } else {
        if (emptyRow) emptyRow.classList.add("hidden");
        if (totalFiltered === 0) {
          if (!noResultsRow) {
            noResultsRow = document.createElement("tr");
            noResultsRow.dataset.dtNoResults = "true";
            noResultsRow.innerHTML =
              '<td class="px-6 py-10 text-center text-sm text-gray-500 italic">No se encontraron resultados con los filtros aplicados.</td>';
            tbody.appendChild(noResultsRow);
          }
          const td = noResultsRow.querySelector("td");
          if (td) td.colSpan = visibleColCount;
        } else if (noResultsRow) {
          noResultsRow.remove();
        }
      }

      // 6. Actualizar texto de paginación y botones
      if (rangeEl) {
        if (totalFiltered === 0) {
          rangeEl.textContent = "0–0 of 0";
        } else {
          rangeEl.textContent = `${startIdx + 1}–${endIdx} of ${totalFiltered}`;
        }
      }
      if (pageInfoEl) {
        pageInfoEl.textContent = `${state.page} / ${currentTotalPages}`;
      }
      if (firstBtn) firstBtn.disabled = state.page <= 1;
      if (prevBtn) prevBtn.disabled = state.page <= 1;
      if (nextBtn) nextBtn.disabled = state.page >= currentTotalPages;
      if (lastBtn) lastBtn.disabled = state.page >= currentTotalPages;
    }

    apply();
  }

  function initAllDataTables() {
    document
      .querySelectorAll("[data-datatable]")
      .forEach((container) => initDataTable(container));
  }

  document.addEventListener("click", () => closeAllColumnMenus(null));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeAllColumnMenus(null);
    }
  });

  document.addEventListener("DOMContentLoaded", initAllDataTables);
  document.body.addEventListener("htmx:afterSwap", initAllDataTables);
  document.body.addEventListener("htmx:afterSettle", initAllDataTables);

  window.DaymDataTables = {
    initAll: initAllDataTables,
    init: initDataTable,
  };
})();
