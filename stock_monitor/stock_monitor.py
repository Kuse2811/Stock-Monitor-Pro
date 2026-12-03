def _on_ui_action(self, entity, attribute, old, new, kwargs):
        val = str(new or "").strip().lstrip("#")
        if not val or val in ("unknown", "unavailable"):
            return

        if val == "info-CLOSE":
            self.selected_info_ticker = None
            self.selected_chart_url = ""
            self.refresh_summary_sensor()
        elif val.startswith("info-GEMINI_REFRESH_"):
            self.handle_info_stock("stock_monitor_info", {"ticker": val[len("info-"):]}, {})
        elif val.startswith("info-"):
            ticker = val[len("info-"):].strip().upper()
            self.handle_info_stock("stock_monitor_info", {"ticker": ticker}, {})
        elif val.startswith("edit-"):
            ticker = val[len("edit-"):].strip().upper()
            self.handle_edit_stock("stock_monitor_edit", {"ticker": ticker}, {})
        elif val.startswith("remove-"):
            ticker = val[len("remove-"):].strip().upper()
            self.handle_remove_stock("stock_monitor_remove", {"ticker": ticker}, {})
        elif val == "briefing-CLOSE":
            if self.entity_exists("input_boolean.stock_show_briefing"):
                self.call_service("input_boolean/turn_off", entity_id="input_boolean.stock_show_briefing")
            self.refresh_summary_sensor()
        elif val == "gemini-qa-CLOSE":
            self.handle_clear_qa_event("stock_monitor_clear_qa", {}, {})
        elif val == "scanner-core-TOGGLE":
            if self.entity_exists("input_boolean.stock_show_scanner_core_rank"):
                self.call_service("input_boolean/toggle", entity_id="input_boolean.stock_show_scanner_core_rank")
            self.refresh_summary_sensor()
        elif val == "scanner-swing-TOGGLE":
            if self.entity_exists("input_boolean.stock_show_scanner_swing_rank"):
                self.call_service("input_boolean/toggle", entity_id="input_boolean.stock_show_scanner_swing_rank")
            self.refresh_summary_sensor()

        self.set_state("input_text.stock_ui_action", state="")
