#ifndef VCI_MUX_H
#define VCI_MUX_H

#ifdef __cplusplus
extern "C" {
#endif

#include "stm32g4xx_hal.h"
#include <stdint.h>

/* Bus channel IDs matching core/stm32_bus.py */
typedef enum {
    VCI_BUS_HSCAN_6_14 = 0x01,  /* HS-CAN / CAN-FD on OBD-II pins 6 & 14 */
    VCI_BUS_MSCAN_3_11 = 0x02,  /* MS-CAN on OBD-II pins 3 & 11 (TMUX1574) */
    VCI_BUS_AUX_12_13  = 0x03   /* AUX / SW-CAN on OBD-II pins 12 & 13 (TMUX1574) */
} VCI_BusChannel_t;

/* TMUX1574RSVR GPIO mapping (adjust to match PCB netlist) */
#ifndef VCI_MUX_SEL_GPIO_Port
#define VCI_MUX_SEL_GPIO_Port   GPIOB
#define VCI_MUX_SEL_Pin         GPIO_PIN_0
#endif

#ifndef VCI_MUX_EN_GPIO_Port
#define VCI_MUX_EN_GPIO_Port    GPIOB
#define VCI_MUX_EN_Pin          GPIO_PIN_1
#endif

void VCI_Mux_Init(void);
HAL_StatusTypeDef VCI_Mux_SelectBus(VCI_BusChannel_t channel);
VCI_BusChannel_t VCI_Mux_GetCurrentBus(void);

#ifdef __cplusplus
}
#endif

#endif /* VCI_MUX_H */
