#include "vci_mux.h"

static VCI_BusChannel_t s_current_bus = VCI_BUS_HSCAN_6_14;

void VCI_Mux_Init(void)
{
    /* Default: HS-CAN on pins 6/14 (dedicated transceiver), TMUX1574 disabled */
    HAL_GPIO_WritePin(VCI_MUX_EN_GPIO_Port, VCI_MUX_EN_Pin, GPIO_PIN_SET);
    HAL_GPIO_WritePin(VCI_MUX_SEL_GPIO_Port, VCI_MUX_SEL_Pin, GPIO_PIN_RESET);
    s_current_bus = VCI_BUS_HSCAN_6_14;
}

HAL_StatusTypeDef VCI_Mux_SelectBus(VCI_BusChannel_t channel)
{
    switch (channel) {
        case VCI_BUS_HSCAN_6_14:
            /* Disable secondary bus mux; FDCAN1 stays on OBD-II pins 6 & 14 */
            HAL_GPIO_WritePin(VCI_MUX_EN_GPIO_Port, VCI_MUX_EN_Pin, GPIO_PIN_SET);
            HAL_GPIO_WritePin(VCI_MUX_SEL_GPIO_Port, VCI_MUX_SEL_Pin, GPIO_PIN_RESET);
            s_current_bus = VCI_BUS_HSCAN_6_14;
            return HAL_OK;

        case VCI_BUS_MSCAN_3_11:
            /* Enable TMUX1574 (EN active-low) and select S1 (OBD-II pins 3 & 11) */
            HAL_GPIO_WritePin(VCI_MUX_SEL_GPIO_Port, VCI_MUX_SEL_Pin, GPIO_PIN_RESET);
            HAL_GPIO_WritePin(VCI_MUX_EN_GPIO_Port, VCI_MUX_EN_Pin, GPIO_PIN_RESET);
            s_current_bus = VCI_BUS_MSCAN_3_11;
            return HAL_OK;

        case VCI_BUS_AUX_12_13:
            /* Enable TMUX1574 (EN active-low) and select S2 (OBD-II pins 12 & 13) */
            HAL_GPIO_WritePin(VCI_MUX_SEL_GPIO_Port, VCI_MUX_SEL_Pin, GPIO_PIN_SET);
            HAL_GPIO_WritePin(VCI_MUX_EN_GPIO_Port, VCI_MUX_EN_Pin, GPIO_PIN_RESET);
            s_current_bus = VCI_BUS_AUX_12_13;
            return HAL_OK;

        default:
            return HAL_ERROR;
    }
}

VCI_BusChannel_t VCI_Mux_GetCurrentBus(void)
{
    return s_current_bus;
}
