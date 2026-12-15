/*
 * AGV Tag - read and write AGV KIM2A route tags (TZBOT TZS-RFID-T0030-B) on a Flipper Zero.
 *
 * Tag format: NXP ICODE SLIX (ISO 15693). The TZBOT reads the tag ID from block 0;
 * the AGV uses the last two bytes: block 0 = 00 00 hi lo  ->  AGV tag "hilo" (e.g. 00 00 00 AC = 00AC).
 *
 * Read:   shows block 0 as the AGV tag number + its route name.
 * Write:  pick a route tag (or type a number), hold the tag to the Flipper; block 0 is written,
 *         then the tag is read again to check it. Only block 0 is changed.
 */
#include <furi.h>
#include <gui/gui.h>
#include <gui/view_dispatcher.h>
#include <gui/modules/submenu.h>
#include <gui/modules/byte_input.h>
#include <gui/modules/widget.h>
#include <notification/notification_messages.h>

#include <nfc/nfc.h>
#include <nfc/nfc_poller.h>
#include <nfc/protocols/slix/slix.h>
#include <nfc/protocols/slix/slix_poller.h>
#include <nfc/protocols/iso15693_3/iso15693_3.h>

#include "agv_route_tags.h"

#define TAG "AgvTag"

typedef enum {
    AgvViewMenu,
    AgvViewRoute,
    AgvViewNumber,
    AgvViewWidget,
} AgvView;

typedef enum {
    AgvModeIdle,
    AgvModeRead,
    AgvModeWrite,
    AgvModeVerify,
} AgvMode;

typedef enum {
    AgvEventTagRead = 100,
    AgvEventWriteOk,
    AgvEventWriteFail,
    AgvEventButtonLeft,
    AgvEventButtonRight,
} AgvEvent;

typedef enum {
    AgvMenuRead,
    AgvMenuRoute,
    AgvMenuNumber,
    AgvMenuAbout,
} AgvMenuItem;

typedef enum {
    AgvScreenNone,
    AgvScreenWait,
    AgvScreenReadResult,
    AgvScreenWriteOk,
    AgvScreenWriteFail,
    AgvScreenAbout,
} AgvScreen;

typedef struct {
    Gui* gui;
    ViewDispatcher* view_dispatcher;
    Submenu* menu;
    Submenu* route;
    ByteInput* number;
    Widget* widget;
    NotificationApp* notifications;

    Nfc* nfc;
    NfcPoller* poller;
    volatile AgvMode mode;

    AgvScreen screen;
    AgvView back_view; // where Back goes from the widget
    uint16_t target_id; // tag number to write
    uint8_t number_buf[2]; // byte input buffer (hi, lo)

    // last read (filled in the NFC thread, used after AgvEventTagRead)
    uint8_t block0[4];
    bool block0_ok;
    uint8_t block2[4];
    bool block2_ok;
    uint8_t uid[8];
    size_t uid_len;
    SlixError write_error;
    FuriString* text;
} AgvApp;

/* ---------- helpers ---------- */

static const char* agv_route_name(uint16_t id) {
    for(size_t i = 0; i < AGV_ROUTE_TAG_COUNT; i++) {
        if(agv_route_tags[i].id == id) return agv_route_tags[i].name;
    }
    return "not in route list";
}

static uint16_t agv_block0_id(const uint8_t* b) {
    return (uint16_t)((b[2] << 8) | b[3]);
}

/* The TZBOT only accepts a tag when block 2 = CRC-16/MODBUS of the 4 bytes of
 * block 0, high byte first, then 00 00 (block 0 00 00 00 AC -> block 2 59 00 00 00). */
static uint16_t agv_crc16_modbus(const uint8_t* d, size_t n) {
    uint16_t crc = 0xFFFF;
    for(size_t i = 0; i < n; i++) {
        crc ^= d[i];
        for(int b = 0; b < 8; b++) crc = (crc & 1) ? (uint16_t)((crc >> 1) ^ 0xA001) : (uint16_t)(crc >> 1);
    }
    return crc;
}

static void agv_make_blocks(uint16_t id, uint8_t* b0, uint8_t* b2) {
    b0[0] = 0x00;
    b0[1] = 0x00;
    b0[2] = (uint8_t)(id >> 8);
    b0[3] = (uint8_t)id;
    const uint16_t crc = agv_crc16_modbus(b0, 4);
    b2[0] = (uint8_t)(crc >> 8);
    b2[1] = (uint8_t)crc;
    b2[2] = 0x00;
    b2[3] = 0x00;
}

// true when block 2 holds the check value the TZBOT expects for block 0
static bool agv_check_ok(const AgvApp* app) {
    if(!app->block0_ok || !app->block2_ok) return false;
    uint8_t b0[4], b2[4];
    agv_make_blocks(agv_block0_id(app->block0), b0, b2);
    return memcmp(app->block0, b0, 4) == 0 && memcmp(app->block2, b2, 4) == 0;
}

static const char* agv_slix_error_text(SlixError e) {
    switch(e) {
    case SlixErrorTimeout:
        return "No answer (tag moved?)";
    case SlixErrorFormat:
        return "Bad answer (CRC)";
    case SlixErrorNotSupported:
        return "Not supported";
    case SlixErrorInternal:
        return "Block is locked";
    case SlixErrorWrongPassword:
        return "Password protected";
    default:
        return "Unknown error";
    }
}

static void agv_poller_stop(AgvApp* app) {
    if(app->poller) {
        nfc_poller_stop(app->poller);
        nfc_poller_free(app->poller);
        app->poller = NULL;
    }
    app->mode = AgvModeIdle;
    notification_message(app->notifications, &sequence_blink_stop);
}

/* ---------- NFC (runs in the NFC worker thread) ---------- */

static NfcCommand agv_poller_callback(NfcGenericEvent event, void* context) {
    AgvApp* app = context;
    const SlixPollerEvent* slix_event = event.event_data;

    if(slix_event->type == SlixPollerEventTypePrivacyUnlockRequest) {
        slix_event->data->privacy_password.password_set = false;
        return NfcCommandContinue;
    }
    if(slix_event->type != SlixPollerEventTypeReady) {
        return NfcCommandContinue; // keep looking for a tag
    }

    const SlixData* slix_data = (const SlixData*)nfc_poller_get_data(app->poller);
    const Iso15693_3Data* iso = slix_get_base_data(slix_data);

    size_t uid_len = 0;
    const uint8_t* uid = iso15693_3_get_uid(iso, &uid_len);
    app->uid_len = MIN(uid_len, sizeof(app->uid));
    memcpy(app->uid, uid, app->uid_len);

    app->block0_ok = iso15693_3_get_block_count(iso) > 0 && iso15693_3_get_block_size(iso) == 4;
    if(app->block0_ok) memcpy(app->block0, iso15693_3_get_block_data(iso, 0), 4);
    app->block2_ok = app->block0_ok && iso15693_3_get_block_count(iso) > 2;
    if(app->block2_ok) memcpy(app->block2, iso15693_3_get_block_data(iso, 2), 4);

    if(app->mode == AgvModeWrite) {
        if(!app->block2_ok) {
            app->write_error = SlixErrorNotSupported;
            view_dispatcher_send_custom_event(app->view_dispatcher, AgvEventWriteFail);
            return NfcCommandStop;
        }
        uint8_t b0[4], b2[4];
        agv_make_blocks(app->target_id, b0, b2);
        app->write_error = slix_poller_write_block((SlixPoller*)event.instance, b0, 0, 4);
        if(app->write_error == SlixErrorNone)
            app->write_error = slix_poller_write_block((SlixPoller*)event.instance, b2, 2, 4);
        view_dispatcher_send_custom_event(
            app->view_dispatcher,
            app->write_error == SlixErrorNone ? AgvEventWriteOk : AgvEventWriteFail);
    } else {
        view_dispatcher_send_custom_event(app->view_dispatcher, AgvEventTagRead);
    }
    return NfcCommandStop;
}

static void agv_poller_start(AgvApp* app, AgvMode mode) {
    agv_poller_stop(app);
    app->mode = mode;
    app->poller = nfc_poller_alloc(app->nfc, NfcProtocolSlix);
    nfc_poller_start(app->poller, agv_poller_callback, app);
    notification_message(app->notifications, &sequence_blink_start_cyan);
}

/* ---------- screens ---------- */

static void agv_button_callback(GuiButtonType result, InputType type, void* context) {
    AgvApp* app = context;
    if(type != InputTypeShort) return;
    if(result == GuiButtonTypeLeft)
        view_dispatcher_send_custom_event(app->view_dispatcher, AgvEventButtonLeft);
    else if(result == GuiButtonTypeRight)
        view_dispatcher_send_custom_event(app->view_dispatcher, AgvEventButtonRight);
}

static void agv_show(AgvApp* app, AgvScreen screen) {
    app->screen = screen;
    view_dispatcher_switch_to_view(app->view_dispatcher, AgvViewWidget);
}

static void agv_show_wait(AgvApp* app, bool write) {
    widget_reset(app->widget);
    if(write) {
        furi_string_printf(app->text, "Write %04X", app->target_id);
        widget_add_string_element(
            app->widget, 64, 2, AlignCenter, AlignTop, FontPrimary, furi_string_get_cstr(app->text));
        widget_add_string_element(
            app->widget, 64, 16, AlignCenter, AlignTop, FontSecondary, agv_route_name(app->target_id));
    } else {
        widget_add_string_element(
            app->widget, 64, 2, AlignCenter, AlignTop, FontPrimary, "Read AGV tag");
    }
    widget_add_string_multiline_element(
        app->widget,
        64,
        34,
        AlignCenter,
        AlignTop,
        FontSecondary,
        "Hold the tag flat on\nthe back of the Flipper");
    agv_show(app, AgvScreenWait);
}

static void agv_show_read_result(AgvApp* app) {
    widget_reset(app->widget);
    if(!app->block0_ok) {
        widget_add_string_element(
            app->widget, 64, 2, AlignCenter, AlignTop, FontPrimary, "Not an AGV tag");
        widget_add_string_multiline_element(
            app->widget, 64, 18, AlignCenter, AlignTop, FontSecondary, "Block 0 could not be read\n(not ICODE SLIX?)");
    } else {
        const uint16_t id = agv_block0_id(app->block0);
        furi_string_printf(app->text, "AGV tag %04X", id);
        widget_add_string_element(
            app->widget, 64, 0, AlignCenter, AlignTop, FontPrimary, furi_string_get_cstr(app->text));
        widget_add_string_element(
            app->widget, 64, 13, AlignCenter, AlignTop, FontSecondary, agv_route_name(id));
        furi_string_printf(
            app->text,
            "Block 0: %02X %02X %02X %02X",
            app->block0[0],
            app->block0[1],
            app->block0[2],
            app->block0[3]);
        if(app->block0[0] || app->block0[1]) furi_string_cat(app->text, " !");
        widget_add_string_element(
            app->widget, 64, 24, AlignCenter, AlignTop, FontSecondary, furi_string_get_cstr(app->text));
        if(app->block2_ok) {
            furi_string_printf(
                app->text,
                "Block 2: %02X %02X  %s",
                app->block2[0],
                app->block2[1],
                agv_check_ok(app) ? "OK" : "BAD!");
        } else {
            furi_string_set(app->text, "Block 2: none  BAD!");
        }
        widget_add_string_element(
            app->widget, 64, 35, AlignCenter, AlignTop, FontSecondary, furi_string_get_cstr(app->text));
        // Copy writes block 0 and a correct block 2, so it also repairs a BAD tag
        widget_add_button_element(
            app->widget, GuiButtonTypeRight, agv_check_ok(app) ? "Copy" : "Fix", agv_button_callback, app);
    }
    widget_add_button_element(app->widget, GuiButtonTypeLeft, "Again", agv_button_callback, app);
    agv_show(app, AgvScreenReadResult);
}

static void agv_show_write_ok(AgvApp* app) {
    widget_reset(app->widget);
    furi_string_printf(app->text, "Written %04X", app->target_id);
    widget_add_string_element(
        app->widget, 64, 0, AlignCenter, AlignTop, FontPrimary, furi_string_get_cstr(app->text));
    widget_add_string_element(
        app->widget, 64, 13, AlignCenter, AlignTop, FontSecondary, agv_route_name(app->target_id));
    widget_add_string_element(
        app->widget, 64, 25, AlignCenter, AlignTop, FontSecondary, "Read back: OK");
    furi_string_printf(
        app->text,
        "B0 %02X%02X%02X%02X  B2 %02X%02X%02X%02X",
        app->block0[0],
        app->block0[1],
        app->block0[2],
        app->block0[3],
        app->block2[0],
        app->block2[1],
        app->block2[2],
        app->block2[3]);
    widget_add_string_element(
        app->widget, 64, 36, AlignCenter, AlignTop, FontSecondary, furi_string_get_cstr(app->text));
    widget_add_button_element(app->widget, GuiButtonTypeLeft, "Done", agv_button_callback, app);
    widget_add_button_element(app->widget, GuiButtonTypeRight, "Next tag", agv_button_callback, app);
    agv_show(app, AgvScreenWriteOk);
}

static void agv_show_write_fail(AgvApp* app, const char* reason) {
    widget_reset(app->widget);
    widget_add_string_element(
        app->widget, 64, 0, AlignCenter, AlignTop, FontPrimary, "Write failed");
    widget_add_string_multiline_element(
        app->widget, 64, 16, AlignCenter, AlignTop, FontSecondary, reason);
    widget_add_button_element(app->widget, GuiButtonTypeLeft, "Back", agv_button_callback, app);
    widget_add_button_element(app->widget, GuiButtonTypeRight, "Retry", agv_button_callback, app);
    agv_show(app, AgvScreenWriteFail);
}

static void agv_show_about(AgvApp* app) {
    widget_reset(app->widget);
    widget_add_text_box_element(
        app->widget,
        0,
        0,
        128,
        64,
        AlignLeft,
        AlignTop,
        "\e#AGV Tag\e#\n"
        "AGV KIM2A TZBOT tags\n"
        "ICODE SLIX: block 0 =\n"
        "00 00 hi lo (00AC),\n"
        "block 2 = CRC-16/MODBUS\n"
        "of block 0 (59 00 00 00)",
        false);
    agv_show(app, AgvScreenAbout);
}

static void agv_start_write(AgvApp* app, uint16_t id) {
    app->target_id = id;
    app->back_view = AgvViewMenu;
    agv_show_wait(app, true);
    agv_poller_start(app, AgvModeWrite);
}

/* ---------- menu callbacks ---------- */

static void agv_menu_callback(void* context, uint32_t index) {
    AgvApp* app = context;
    switch(index) {
    case AgvMenuRead:
        app->back_view = AgvViewMenu;
        agv_show_wait(app, false);
        agv_poller_start(app, AgvModeRead);
        break;
    case AgvMenuRoute:
        view_dispatcher_switch_to_view(app->view_dispatcher, AgvViewRoute);
        break;
    case AgvMenuNumber:
        app->number_buf[0] = (uint8_t)(app->target_id >> 8);
        app->number_buf[1] = (uint8_t)app->target_id;
        view_dispatcher_switch_to_view(app->view_dispatcher, AgvViewNumber);
        break;
    case AgvMenuAbout:
        app->back_view = AgvViewMenu;
        agv_show_about(app);
        break;
    }
}

static void agv_route_callback(void* context, uint32_t index) {
    AgvApp* app = context;
    agv_start_write(app, agv_route_tags[index].id);
    app->back_view = AgvViewRoute;
}

static void agv_number_callback(void* context) {
    AgvApp* app = context;
    agv_start_write(app, (uint16_t)((app->number_buf[0] << 8) | app->number_buf[1]));
    app->back_view = AgvViewNumber;
}

/* ---------- events ---------- */

static bool agv_custom_event_callback(void* context, uint32_t event) {
    AgvApp* app = context;
    // an NFC result that arrives after Back (poller already stopped) is ignored
    if((event == AgvEventTagRead || event == AgvEventWriteOk || event == AgvEventWriteFail) &&
       app->mode == AgvModeIdle) {
        return true;
    }
    switch(event) {
    case AgvEventTagRead:
        if(app->mode == AgvModeVerify) {
            agv_poller_stop(app);
            if(agv_check_ok(app) && agv_block0_id(app->block0) == app->target_id) {
                notification_message(app->notifications, &sequence_success);
                agv_show_write_ok(app);
            } else {
                notification_message(app->notifications, &sequence_error);
                uint8_t b0[4], b2[4];
                agv_make_blocks(app->target_id, b0, b2);
                furi_string_printf(
                    app->text,
                    "Read back B0 %02X%02X%02X%02X\nB2 %02X%02X%02X%02X, wanted\nB0 %02X%02X%02X%02X B2 %02X%02X%02X%02X",
                    app->block0[0],
                    app->block0[1],
                    app->block0[2],
                    app->block0[3],
                    app->block2[0],
                    app->block2[1],
                    app->block2[2],
                    app->block2[3],
                    b0[0], b0[1], b0[2], b0[3], b2[0], b2[1], b2[2], b2[3]);
                agv_show_write_fail(app, furi_string_get_cstr(app->text));
            }
        } else {
            agv_poller_stop(app);
            notification_message(app->notifications, &sequence_success);
            agv_show_read_result(app);
        }
        return true;
    case AgvEventWriteOk:
        // read the tag again to check what is really on it
        agv_poller_start(app, AgvModeVerify);
        return true;
    case AgvEventWriteFail:
        agv_poller_stop(app);
        notification_message(app->notifications, &sequence_error);
        agv_show_write_fail(app, agv_slix_error_text(app->write_error));
        return true;
    case AgvEventButtonLeft:
        if(app->screen == AgvScreenReadResult) { // Again
            agv_show_wait(app, false);
            agv_poller_start(app, AgvModeRead);
        } else { // Done / Back
            view_dispatcher_switch_to_view(app->view_dispatcher, app->back_view);
            app->screen = AgvScreenNone;
        }
        return true;
    case AgvEventButtonRight:
        if(app->screen == AgvScreenReadResult) { // Copy this number to another tag
            agv_start_write(app, agv_block0_id(app->block0));
            app->back_view = AgvViewMenu;
        } else if(app->screen == AgvScreenWriteOk || app->screen == AgvScreenWriteFail) {
            AgvView back = app->back_view; // Next tag / Retry: same number again
            agv_show_wait(app, true);
            agv_poller_start(app, AgvModeWrite);
            app->back_view = back;
        }
        return true;
    }
    return false;
}

static uint32_t agv_nav_menu(void* context) {
    UNUSED(context);
    return AgvViewMenu;
}

static bool agv_navigation_callback(void* context) {
    // Back on the main menu: exit (false). Back on the widget: stop any NFC activity and
    // go back where we came from.
    AgvApp* app = context;
    if(app->screen == AgvScreenNone) return false;
    agv_poller_stop(app);
    app->screen = AgvScreenNone;
    view_dispatcher_switch_to_view(app->view_dispatcher, app->back_view);
    return true;
}

/* ---------- app ---------- */

static AgvApp* agv_app_alloc(void) {
    AgvApp* app = malloc(sizeof(AgvApp));
    memset(app, 0, sizeof(AgvApp));
    app->text = furi_string_alloc();
    app->target_id = agv_route_tags[0].id;
    app->back_view = AgvViewMenu;

    app->gui = furi_record_open(RECORD_GUI);
    app->notifications = furi_record_open(RECORD_NOTIFICATION);
    app->nfc = nfc_alloc();

    app->view_dispatcher = view_dispatcher_alloc();
    view_dispatcher_set_event_callback_context(app->view_dispatcher, app);
    view_dispatcher_set_custom_event_callback(app->view_dispatcher, agv_custom_event_callback);

    app->menu = submenu_alloc();
    submenu_set_header(app->menu, "AGV Tag (TZBOT)");
    submenu_add_item(app->menu, "Read tag", AgvMenuRead, agv_menu_callback, app);
    submenu_add_item(app->menu, "Write route tag", AgvMenuRoute, agv_menu_callback, app);
    submenu_add_item(app->menu, "Write number (hex)", AgvMenuNumber, agv_menu_callback, app);
    submenu_add_item(app->menu, "About", AgvMenuAbout, agv_menu_callback, app);
    view_dispatcher_add_view(app->view_dispatcher, AgvViewMenu, submenu_get_view(app->menu));

    app->route = submenu_alloc();
    submenu_set_header(app->route, "Route tags (AGV1)");
    for(size_t i = 0; i < AGV_ROUTE_TAG_COUNT; i++) {
        furi_string_printf(app->text, "%04X %s", agv_route_tags[i].id, agv_route_tags[i].name);
        submenu_add_item(app->route, furi_string_get_cstr(app->text), i, agv_route_callback, app);
    }
    view_set_previous_callback(submenu_get_view(app->route), agv_nav_menu);
    view_dispatcher_add_view(app->view_dispatcher, AgvViewRoute, submenu_get_view(app->route));

    app->number = byte_input_alloc();
    byte_input_set_header_text(app->number, "AGV tag number (hex)");
    byte_input_set_result_callback(
        app->number, agv_number_callback, NULL, app, app->number_buf, sizeof(app->number_buf));
    view_set_previous_callback(byte_input_get_view(app->number), agv_nav_menu);
    view_dispatcher_add_view(app->view_dispatcher, AgvViewNumber, byte_input_get_view(app->number));

    app->widget = widget_alloc();
    view_dispatcher_add_view(app->view_dispatcher, AgvViewWidget, widget_get_view(app->widget));
    view_dispatcher_set_navigation_event_callback(app->view_dispatcher, agv_navigation_callback);

    view_dispatcher_attach_to_gui(app->view_dispatcher, app->gui, ViewDispatcherTypeFullscreen);
    return app;
}

static void agv_app_free(AgvApp* app) {
    agv_poller_stop(app);
    view_dispatcher_remove_view(app->view_dispatcher, AgvViewMenu);
    view_dispatcher_remove_view(app->view_dispatcher, AgvViewRoute);
    view_dispatcher_remove_view(app->view_dispatcher, AgvViewNumber);
    view_dispatcher_remove_view(app->view_dispatcher, AgvViewWidget);
    submenu_free(app->menu);
    submenu_free(app->route);
    byte_input_free(app->number);
    widget_free(app->widget);
    view_dispatcher_free(app->view_dispatcher);
    nfc_free(app->nfc);
    furi_record_close(RECORD_NOTIFICATION);
    furi_record_close(RECORD_GUI);
    furi_string_free(app->text);
    free(app);
}

int32_t agv_tag_app(void* p) {
    UNUSED(p);
    AgvApp* app = agv_app_alloc();
    view_dispatcher_switch_to_view(app->view_dispatcher, AgvViewMenu);
    view_dispatcher_run(app->view_dispatcher);
    agv_app_free(app);
    return 0;
}
