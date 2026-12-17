// Generated from profiles/agv1_kim.json (AGV1 KIM2A) - route tags
#pragma once
#include <stdint.h>

typedef struct {
    uint16_t id;
    const char* name;
} AgvRouteTag;

static const AgvRouteTag agv_route_tags[] = {
    {0x0014, "SLOW zone"},
    {0x001C, "MEDIUM curve"},
    {0x0015, "MEDIUM zone"},
    {0x0016, "HIGH zone"},
    {0x00AA, "Fork 1 SCB"},
    {0x00AB, "Fork 2 Companion Flange"},
    {0x00AC, "Fork 3 Hsg End"},
    {0x00AD, "Fork 4 Shaft Yoke/Spline"},
    {0x00AE, "Fork 5 Tube Yoke C"},
    {0x00AF, "Fork 6 Flange Yoke A"},
    {0x00B0, "Fork 7 Tube Yoke A"},
    {0x00B1, "Fork 8 Sleeve Yoke B"},
    {0x00B2, "Fork 9 Sleeve Yoke A"},
    {0x00B3, "Fork 10 Tube Yoke"},
    {0x00B4, "Fork 11 Flange Yoke B"},
    {0x00B5, "Fork 12 Flange Yoke C"},
    {0x00C1, "Line 1 SCB"},
    {0x00C2, "Line 2 Companion Flange"},
    {0x00C3, "Line 3 Hsg End"},
    {0x00C4, "Line 4 Shaft Yoke/Spline"},
    {0x00C5, "Line 5 Tube Yoke C"},
    {0x00C6, "Line 6 Flange Yoke A"},
    {0x00C7, "Line 7 Tube Yoke A"},
    {0x00C8, "Line 8 Sleeve Yoke B"},
    {0x00C9, "Line 9 Sleeve Yoke A"},
    {0x00CA, "Line 10 Tube Yoke"},
    {0x00CB, "Line 11 Flange Yoke B"},
    {0x00CE, "Line 12 Flange Yoke C"},
    {0x00BA, "Right track"},
    {0x00BB, "Left track (merge)"},
    {0x00BC, "Branch exit"},
    {0x00D1, "Straight start"},
    {0x00D2, "Straight end"},
    {0x00CC, "Station 0 (trolley)"},
    {0x0078, "Station 1 (trolley)"},
    {0x00CD, "Station 2 (trolley)"},
    {0x000C, "Checkpoint 4 s"},
    {0x0000, "Homepost"},
};

#define AGV_ROUTE_TAG_COUNT (sizeof(agv_route_tags) / sizeof(agv_route_tags[0]))
