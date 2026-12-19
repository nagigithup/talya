/* FDI chart order and template mapping adapted from React Advanced Odontogram.
 * Original artwork and numbering logic (c) Zoltán Dul, MIT (see /assets/talya/odontogram/NOTICE.md).
 */
(() => {
  const TAB = 'custom_talya_dental_tab';
  const FIELD = 'custom_talya_dental_chart';
  const ROLE = 'Talya Dental Practitioner';
  const SPRITE = '/assets/talya/odontogram/teeth.svg';
  const STYLES = '/assets/talya/css/talya_dental_chart.css';
  const escape = value => frappe.utils.escape_html(String(value ?? ''));
  const surfaces = {
    Mesial: __('Mesial'), Distal: __('Distal'), Buccal: __('Buccal'), Labial: __('Labial'),
    Lingual: __('Lingual'), Palatal: __('Palatal'), Occlusal: __('Occlusal'), Incisal: __('Incisal'),
  };
  const statuses = {
    'Existing Finding': __('Existing Finding'), Planned: __('Planned'), Completed: __('Completed'),
  };
  const modes = {permanent: __('Permanent'), primary: __('Primary'), mixed: __('Mixed')};
  const jaws = [[__('Upper arch'), 1, 2], [__('Lower arch'), 4, 3]];
  const call = async (name, args, type = 'GET') => {
    const response = await frappe.call({method: `talya.dental_chart.${name}`, args, type});
    return response.message;
  };

  function tooth(code) {
    const quadrant = Math.floor(code / 10);
    const templates = [0, 1, 1, 3, 3, 5, 5, 7, 7];
    const mirror = [2, 4, 6, 8].includes(quadrant);
    const lower = [3, 4, 7, 8].includes(quadrant);
    const transform = `${mirror ? 'scaleX(-1)' : ''} ${lower ? 'rotate(180deg)' : ''}`;
    return `<button type="button" class="talya-dental-tooth" data-tooth="${code}" aria-pressed="false">
      <svg aria-hidden="true" focusable="false" style="transform:${transform}">
        <use href="${SPRITE}#tooth-${templates[quadrant] * 10 + code % 10}"></use>
      </svg><bdi dir="ltr">${code}</bdi>
    </button>`;
  }

  function archGroup(isPrimary) {
    const count = isPrimary ? 5 : 8;
    const offset = isPrimary ? 4 : 0;
    const name = isPrimary ? __('Primary teeth') : __('Permanent teeth');
    function quadrant(number, reverse) {
      const codes = Array.from({length: count}, (_, index) => (number + offset) * 10 + index + 1);
      return `<div class="talya-dental-quadrant" style="--tooth-count:${count}">
        ${(reverse ? codes.reverse() : codes).map(tooth).join('')}
      </div>`;
    }
    return `<section class="talya-dental-dentition" data-dentition="${isPrimary ? 'primary' : 'permanent'}">
      <h3 dir="auto">${escape(name)}</h3>
      ${jaws.map(([label, right, left]) => `<p class="talya-dental-jaw-label" dir="auto">${escape(label)}</p>
        <div class="talya-dental-jaw" role="group" aria-label="${escape(`${name} · ${label}`)}">
          ${quadrant(right, true)}${quadrant(left, false)}
        </div>`).join('')}
    </section>`;
  }

  function showTab(frm, show) {
    if (!frm.get_field(FIELD)) return;
    frm.toggle_display(FIELD, show);
    // Desk keeps Tab Breaks in layout.tabs, outside the usual field map.
    const tab = frm.layout.tabs.find(candidate => candidate.df.fieldname === TAB);
    if (tab) tab.df.hidden = show ? 0 : 1;
    frm.layout.refresh_sections();
  }

  class DentalChart {
    constructor(frm, access, view) {
      this.frm = frm;
      this.view = view;
      this.encounter = frm.doc.name;
      this.access = access;
      this.marked = new Set(access.charted_teeth);
      this.mode = 'mixed';
      this.sequence = 0;
      this.wrapper = frm.get_field(FIELD).$wrapper;
      this.render();
    }

    active() {
      return this.frm.__talyaDentalView === this.view && this.frm.doc.name === this.encounter
        && window.cur_frm === this.frm && frappe.get_route()[1] === 'Patient Encounter';
    }

    render() {
      this.wrapper.html(`<section class="talya-dental-chart" aria-label="${escape(__('Dental Chart'))}">
        <div class="talya-dental-toolbar">
          <h2>${escape(__('Dental Chart'))}</h2>
          <div class="talya-dental-mode" role="group" aria-label="${escape(__('Dentition'))}">
            ${Object.entries(modes).map(([value, label]) => `<button type="button" class="btn btn-sm" data-mode="${value}">${escape(label)}</button>`).join('')}
          </div>
        </div>
        <p class="talya-dental-guide text-muted">${escape(__('Select a tooth to view its entries and visit history. Tooth codes use FDI notation.'))}</p>
        <p class="talya-dental-narrow-hint text-muted small">${escape(__('Scroll across the arches to see both sides.'))}</p>
        <div class="talya-dental-arch-panel">
          <div class="talya-dental-orientation" dir="ltr">
            <span dir="auto">${escape(__('Patient Right'))}</span><span dir="auto">${escape(__('Patient Left'))}</span>
          </div>
          <div class="talya-dental-scroll" dir="ltr" tabindex="0" role="group" aria-label="${escape(__('Tooth arches'))}">
            <div class="talya-dental-anatomy" dir="ltr">
              <div data-arches></div>
            </div>
          </div>
        </div>
        <span class="talya-dental-marker small">${escape(__('Entry in this encounter'))}</span>
        <div class="talya-dental-detail" data-details></div>
      </section>`);
      this.root = this.wrapper.find('.talya-dental-chart');
      this.details = this.root.find('[data-details]');
      this.root.on('click', '[data-mode]', event => this.setMode(event.currentTarget.dataset.mode));
      this.root.on('click', '[data-tooth]', event => this.select(event.currentTarget.dataset.tooth));
      this.root.on('click', '[data-edit]', event => {
        const entry = this.data?.current.find(row => row.name === event.currentTarget.dataset.edit);
        if (entry) this.edit(entry);
      });
      this.root.on('click', '[data-add]', () => this.edit());
      this.root.on('click', '[data-cancel]', () => this.renderTooth());
      this.root.on('click', '[data-save]', event => this.save(event.currentTarget.closest('.talya-dental-editor')));
      this.root.on('keydown', '.talya-dental-editor input', event => {
        if (event.key !== 'Enter' || event.originalEvent?.isComposing) return;
        event.preventDefault();
        this.save(event.currentTarget.closest('.talya-dental-editor'));
      });
      this.setMode(this.mode);
    }

    setMode(mode) {
      this.mode = mode;
      this.root.find('[data-mode]').each((_, button) => {
        const pressed = button.dataset.mode === mode;
        button.setAttribute('aria-pressed', String(pressed));
        button.classList.toggle('btn-primary', pressed);
        button.classList.toggle('btn-default', !pressed);
      });
      const contents = `${mode === 'primary' ? '' : archGroup(false)}${mode === 'permanent' ? '' : archGroup(true)}`;
      this.root.find('[data-arches]').html(contents);
      if (this.selected && !this.root.find(`[data-tooth="${this.selected}"]`).length) {
        this.sequence++;
        this.selected = null;
        this.data = null;
        this.details.empty();
      }
      this.syncTeeth();
    }

    syncTeeth() {
      this.root.find('[data-tooth]').each((_, button) => {
        const code = button.dataset.tooth;
        const marked = this.marked.has(code);
        button.dataset.charted = String(marked);
        button.setAttribute('aria-pressed', String(code === this.selected));
        button.setAttribute('aria-label', marked ? __('Tooth {0}, entry in this encounter', [code]) : __('Tooth {0}', [code]));
      });
    }

    async select(code) {
      const run = ++this.sequence;
      this.selected = code;
      this.data = null;
      this.syncTeeth();
      this.details.html(`<p role="status">${escape(__('Loading tooth entries…'))}</p>`);
      try {
        const data = await call('get_tooth', {encounter: this.encounter, tooth_code: code});
        if (!this.active() || run !== this.sequence) return;
        this.data = data;
        this.renderTooth();
      } catch {
        if (this.active() && run === this.sequence) {
          this.details.html(`<p role="alert">${escape(__('Could not load the tooth entries. Select the tooth to retry.'))}</p>`);
        }
      }
    }

    renderTooth() {
      const title = __('Tooth {0}', [this.selected]);
      const editable = this.data.editable && this.access.editable;
      this.details.html(`<h3 aria-live="polite">${escape(title)}</h3>
        ${editable ? `<div class="talya-dental-actions mb-3"><button type="button" class="btn btn-primary btn-sm" data-add>${escape(__('Add dental entry'))}</button></div>`
          : `<p class="text-muted">${escape(__('Dental entries are read-only for this encounter.'))}</p>`}
        <div data-editor></div>
        <div class="talya-dental-records">
          <section aria-label="${escape(__('Current encounter'))}"><h3>${escape(__('Current encounter'))}</h3>${this.entryList(this.data.current, editable)}</section>
          <section aria-label="${escape(__('Previous visits'))}"><h3>${escape(__('Previous visits'))}</h3>${this.entryList(this.data.history, false, true)}</section>
        </div>`);
    }

    entryList(rows, editable, prior = false) {
      if (!rows.length) return `<p class="text-muted">${escape(prior ? __('No previous entries for this tooth.') : __('No entries for this tooth in this encounter.'))}</p>`;
      return rows.map(row => {
        const date = prior ? frappe.datetime.str_to_user(row.encounter_date) : '';
        const meta = [statuses[row.status], surfaces[row.surface], date, prior && row.practitioner_name].filter(Boolean);
        if (!prior && this.access.riayati_review) {
          if (row.finding_key) meta.push(__('Finding key — {0}', [row.finding_key]));
          if (row.procedure_key) meta.push(__('Procedure key — {0}', [row.procedure_key]));
        }
        return `<article class="talya-dental-entry"><div class="talya-dental-entry-header">
          <strong dir="auto">${escape(row.finding_or_procedure)}</strong>
          ${editable ? `<button type="button" class="btn btn-default btn-xs" data-edit="${escape(row.name)}">${escape(__('Edit dental entry'))}</button>` : ''}
          </div><p class="text-muted small">${meta.map(escape).join(' · ')}</p>${row.notes ? `<p dir="auto">${escape(row.notes)}</p>` : ''}</article>`;
      }).join('');
    }

    edit(entry) {
      if (!this.data.editable || !this.access.editable) return;
      if (this.frm.is_dirty()) {
        frappe.msgprint(__('Save the encounter before recording dental entries.'));
        return;
      }
      const field = this.details.find('[data-editor]');
      const opts = (mapping, selected) => Object.entries(mapping).map(([key, label]) =>
        `<option value="${escape(key)}"${key === selected ? ' selected' : ''}>${escape(label)}</option>`).join('');
      this.editing = entry ?? null;
      this.requestId = Array.from(crypto.getRandomValues(new Uint8Array(16)), part => part.toString(16).padStart(2, '0')).join('');
      // Desk already wraps encounter fields in a form.
      field.html(`<div class="talya-dental-editor">
        <div class="talya-dental-editor-fields">
          <label>${escape(__('Status'))}<select name="status" class="form-control" required>${opts(statuses, entry?.status)}</select></label>
          <label>${escape(__('Tooth surface'))}<select name="surface" class="form-control"><option value="">${escape(__('No surface selected'))}</option>${opts(surfaces, entry?.surface)}</select></label>
          <label class="talya-dental-finding">${escape(__('Finding or procedure'))}<input name="finding_or_procedure" class="form-control" dir="auto" required maxlength="140" value="${escape(entry?.finding_or_procedure)}"></label>
          ${this.access.riayati_review ? `
            <label>${escape(__('Local dental finding key'))}<input name="finding_key" class="form-control" dir="ltr" maxlength="80" value="${escape(entry?.finding_key)}"></label>
            <label>${escape(__('Local dental procedure key'))}<input name="procedure_key" class="form-control" dir="ltr" maxlength="80" value="${escape(entry?.procedure_key)}"></label>
            <small class="text-muted">${escape(__('Optional local mapping keys only. Do not enter clinical text.'))}</small>` : ''}
          <label class="talya-dental-notes">${escape(__('Notes'))}<textarea name="notes" class="form-control" dir="auto" maxlength="4000">${escape(entry?.notes)}</textarea></label>
        </div>
        <div class="talya-dental-actions"><button class="btn btn-primary btn-sm" type="button" data-save>${escape(__('Save dental entry'))}</button><button class="btn btn-default btn-sm" type="button" data-cancel>${escape(__('Cancel'))}</button></div>
        <p role="status" data-save-status></p>
      </div>`);
      field.find('input[name="finding_or_procedure"]').trigger('focus');
    }

    async save(editor) {
      if (this.saving) return;
      if (this.frm.is_dirty()) {
        frappe.msgprint(__('Save the encounter before recording dental entries.'));
        return;
      }
      const fields = [...editor.querySelectorAll('input, select, textarea')];
      if (fields.some(field => !field.reportValidity())) return;
      const code = this.selected;
      const entry = this.editing;
      const values = Object.fromEntries(fields.map(field => [field.name, field.value]));
      for (const key of ['finding_key', 'procedure_key']) {
        if (!values[key] && !entry?.[key]) delete values[key];
      }
      const run = this.sequence;
      this.saving = true;
      $(editor).find('button').prop('disabled', true);
      try {
        await call('save_entry', {...values, encounter: this.encounter, tooth_code: code,
          entry: entry?.name, modified: entry?.modified, request_id: this.requestId}, 'POST');
        if (!this.active()) return;
        this.marked.add(code);
        this.syncTeeth();
        if (run === this.sequence) await this.select(code);
        frappe.show_alert({message: __('Dental entry saved.'), indicator: 'green'});
      } catch {
        if (this.active() && run === this.sequence) {
          $(editor).find('[data-save-status]').text(__('Could not save the dental entry.'));
        }
      } finally {
        this.saving = false;
        $(editor).find('button').prop('disabled', false);
      }
    }
  }

  function removeReview(frm) {
    frm.remove_custom_button(__('Riayati Readiness'));
    frm.__talyaReviewDialog?.hide();
    frm.__talyaReviewDialog = null;
  }

  function addReview(frm, active) {
    const label = __('Riayati Readiness');
    let busy = false;
    frm.add_custom_button(label, async () => {
      if (!active() || busy) return;
      if (frm.is_dirty()) {
        frappe.msgprint(__('Save the encounter before reviewing readiness.'));
        return;
      }
      busy = true;
      try {
        const data = await frappe.xcall('talya.riayati_dental.encounter_readiness', {encounter: frm.doc.name});
        if (!active() || frm.is_dirty()) return;
        const dialog = new frappe.ui.Dialog({
          title: label, size: 'large',
          fields: [{fieldname: 'review', fieldtype: 'HTML'}],
        });
        const root = dialog.fields_dict.review.$wrapper.empty();
        const add = (parent, tag, text, cls = '') =>
          $(document.createElement(tag)).addClass(cls).text(text).appendTo(parent);
        add(root, 'p', __('Offline review of this saved visit only. These checks do not establish MOHAP compliance.'), 'text-muted');
        const states = {
          Pass: __('Passed'), Missing: __('Needs review'), Unverified: __('Unverified'),
          Unassessed: __('Unassessed'), 'Not applicable': __('Not applicable'),
        };
        const checks = new Map(data.checks.map(check => [check.area, check]));
        const groups = [
          [__('Patient identity readiness'), ['demographics']],
          [__('Practitioner readiness'), ['credentials']],
          [__('Consent readiness'), ['consent']],
          [__('Clinical coding readiness'), ['diagnosis', 'medications', 'procedures', 'allergies']],
          [__('Dental readiness'), ['dental']],
          [__('Visit documentation'), ['encounter', 'facility', 'vitals', 'notes']],
        ];
        const panels = add(root, 'div', '', 'talya-review-panels');
        for (const [title, areas] of groups) {
          const panel = add(panels, 'section', '', 'talya-review-panel');
          add(panel, 'h5', title);
          for (const area of areas) {
            const check = checks.get(area);
            const row = add(panel, 'div', '', 'talya-review-row');
            add(row, 'span', check.label);
            const badge = [states[check.state], check.severity && check.severity !== check.state && __(check.severity)];
            const tone = check.state === 'Pass' ? 'green' : check.state === 'Missing' ? 'orange' : 'gray';
            add(row, 'span', badge.filter(Boolean).join(' · '), 'indicator-pill ' + tone);
            if (area === 'consent') add(panel, 'p', __('Decision on file — {0}', [__(data.consent)]));
            if (area === 'dental' && data.expected) {
              add(panel, 'p', __('Mapped dental codes — {0} of {1}', [data.mapped, data.expected]));
            }
            if (check.guidance) add(panel, 'p', check.guidance, 'text-muted');
          }
        }
        frm.__talyaReviewDialog = dialog;
        dialog.show();
      } catch {
        if (active()) {
          removeReview(frm);
          frappe.show_alert({message: __('Riayati review is unavailable for this encounter.'), indicator: 'orange'});
        }
      } finally {
        busy = false;
      }
    });
  }

  async function refresh(frm) {
    removeReview(frm);
    const view = {};
    frm.__talyaDentalView = view;
    showTab(frm, false);
    const field = frm.get_field(FIELD);
    if (!field) return;
    field.$wrapper.empty();
    if (frm.is_new() || !frappe.user.has_role(ROLE)) return;
    const name = frm.doc.name;
    const active = () => frm.__talyaDentalView === view && frm.doc.name === name && window.cur_frm === frm;
    try {
      const access = await call('get_chart_context', {encounter: name});
      if (!access.allowed || !active()) return;
      await frappe.require(STYLES);
      if (!active()) return;
      new DentalChart(frm, access, view);
      showTab(frm, true);
      if (access.riayati_review) addReview(frm, active);
    } catch {
      if (active()) showTab(frm, false);
    }
  }

  function hideOnIdentityChange(frm) {
    removeReview(frm);
    frm.__talyaDentalView = null;
    showTab(frm, false);
    frm.get_field(FIELD)?.$wrapper.empty();
  }

  frappe.ui.form.on('Patient Encounter', {refresh, patient: hideOnIdentityChange, practitioner: hideOnIdentityChange, company: frm => removeReview(frm)});
})();
