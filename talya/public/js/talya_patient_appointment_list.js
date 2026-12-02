(() => {
  const settings = frappe.listview_settings['Patient Appointment'];
  const standardIndicator = settings.get_indicator;
  const source = 'custom_talya_booking_source';
  const state = 'custom_talya_confirmation_state';
  const attended = ['Checked In', 'Checked Out', 'Closed'];
  const online = source + ',=,Online';
  const confirmed = online + '|' + state + ',=,Confirmed';

  // Numeric-leading appointment IDs must keep their component order in Arabic.
  frappe.dom.set_style(`
    body[data-route^="List/Patient Appointment/"] .list-row-col[data-fieldname="name"] a {
      direction: ltr;
      unicode-bidi: isolate;
    }
  `, 'talya-appointment-list-ids');

  // Frappe's form toolbar and list both call this indicator. Fetch online fields
  // in the list as well, and allow pending rows with a blank Healthcare status.
  settings.add_fields = [...new Set([...(settings.add_fields || []), source, state, 'status'])];
  settings.filters = (settings.filters || []).filter(
    ([field, operator, value]) => !(field === 'status' && operator === '=' && value === 'Open')
  );
  settings.get_indicator = doc => {
    if (doc[source] === 'Online') {
      if (doc[state] === 'Rejected') {
        return [__('Rejected'), 'red', online + '|' + state + ',=,Rejected'];
      }
      if (doc[state] === 'Cancelled' || doc.status === 'Cancelled' || doc.docstatus === 2) {
        return [__('Cancelled'), 'red', online + '|status,=,Cancelled|' + state + ',!=,Rejected'];
      }
      if (doc[state] === 'Pending') {
        return [__('Pending Website Booking'), 'orange', online + '|' + state + ',=,Pending'];
      }
      if (doc[state] === 'Confirmed') {
        if (attended.includes(doc.status)) {
          return [__('Completed'), 'blue', confirmed + '|status,in,' + attended.join(',')];
        }
        if (doc.status === 'No Show') {
          return [__('No Show'), 'pink', confirmed + '|status,=,No Show'];
        }
        return [
          __('Confirmed Booking'), 'green',
          confirmed + '|status,not in,' + [...attended, 'No Show', 'Cancelled'].join(','),
        ];
      }
    }
    if (doc.status) return standardIndicator(doc);
  };
})();
